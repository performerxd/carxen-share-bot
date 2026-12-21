"""Web hardening helpers: client IP extraction, login throttling, headers, request metadata."""
import ipaddress
import threading
import time
from collections import deque
from urllib.parse import urlsplit

from app.core.config import settings

STATE_CHANGING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

MAX_ADMIN_BODY_BYTES = 2 * 1024 * 1024  # 2 MiB for admin form posts

# ---------------------------------------------------------------------------
# Client IP
# ---------------------------------------------------------------------------


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def client_ip(request) -> str:
    """Real client IP from the reverse proxy.

    Only the value appended by Caddy is trusted: Caddy appends the actual peer
    address as the RIGHTMOST entry of X-Forwarded-For, while anything to the
    left may have been supplied by the client. Client-controlled headers such
    as CF-Connecting-IP / X-Real-IP are ignored.
    """
    raw = request.headers.get("x-forwarded-for") or ""
    if raw:
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        for candidate in reversed(parts):
            if _is_ip(candidate):
                return candidate
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def parse_user_agent(ua: str) -> str:
    ua = (ua or "").strip()
    if not ua:
        return "Unknown client"
    browser = "Unknown browser"
    low = ua.lower()
    for needle, label in (
        ("edg/", "Edge"),
        ("opr/", "Opera"),
        ("chrome/", "Chrome"),
        ("firefox/", "Firefox"),
        ("safari/", "Safari"),
        ("curl/", "curl"),
        ("python-httpx", "httpx"),
        ("python-requests", "requests"),
        ("postmanruntime", "Postman"),
        ("bot", "Bot"),
    ):
        if needle in low:
            browser = label
            break
    os_name = "Unknown OS"
    for needle, label in (
        ("windows", "Windows"),
        ("android", "Android"),
        ("iphone", "iOS"),
        ("ipad", "iPadOS"),
        ("mac os x", "macOS"),
        ("macintosh", "macOS"),
        ("linux", "Linux"),
    ):
        if needle in low:
            os_name = label
            break
    return f"{browser} on {os_name}"


def request_meta(request) -> dict:
    ua = request.headers.get("user-agent", "")
    return {
        "ip": client_ip(request),
        "user_agent": ua[:300],
        "device": parse_user_agent(ua),
        "forwarded_for": (request.headers.get("x-forwarded-for") or "")[:300],
        "path": str(request.url.path),
    }


# ---------------------------------------------------------------------------
# Login brute-force protection (in-process; single app container)
# ---------------------------------------------------------------------------

USERNAME_MAX_LEN = 64
GLOBAL_FAIL_LIMIT = 120
GLOBAL_FAIL_WINDOW = 300  # seconds


def sanitize_username(raw: str) -> tuple[str, bool]:
    """Return (normalized_username, valid).

    Caps length and strips non-printable characters so attacker-supplied
    usernames cannot create unbounded throttle keys or oversized audit rows.
    """
    text = (raw or "").strip()
    if not text or len(text) > USERNAME_MAX_LEN or not text.isprintable() or any(c.isspace() for c in text):
        cleaned = "".join(ch for ch in text[:USERNAME_MAX_LEN] if ch.isprintable()).strip()
        return (cleaned or "(empty)"), False
    return text, True


_guard_lock = threading.Lock()
_failures: dict[str, deque[float]] = {}
_locked_until: dict[str, float] = {}
_global_failures: deque[float] = deque()
_MAX_THROTTLE_KEYS = 2000


def _limit() -> tuple[int, int]:
    max_attempts = max(1, int(settings.login_max_attempts or 5))
    lock_seconds = max(1, int(settings.login_lock_seconds or 900))
    return max_attempts, lock_seconds


def _prune(key: str, now: float, window: float) -> None:
    q = _failures.get(key)
    if q is None:
        return
    while q and now - q[0] > window:
        q.popleft()
    if not q:
        _failures.pop(key, None)


def _cleanup_locked(now: float, window: float) -> None:
    """Drop stale keys so the throttle maps cannot grow without bound. Caller holds _guard_lock."""
    for key in list(_failures):
        _prune(key, now, window)
    for key in list(_locked_until):
        if _locked_until[key] <= now:
            _locked_until.pop(key, None)
    while len(_failures) > _MAX_THROTTLE_KEYS:
        _failures.pop(next(iter(_failures)))
    while len(_locked_until) > _MAX_THROTTLE_KEYS:
        _locked_until.pop(next(iter(_locked_until)))


def global_limited() -> bool:
    """True when too many failed logins happened from everywhere recently."""
    now = time.time()
    with _guard_lock:
        while _global_failures and now - _global_failures[0] > GLOBAL_FAIL_WINDOW:
            _global_failures.popleft()
        return len(_global_failures) >= GLOBAL_FAIL_LIMIT


def locked_seconds(ip: str, username: str = "") -> int:
    """Seconds remaining on an active lock for this IP or username (0 = not locked)."""
    now = time.time()
    keys = [f"ip:{ip}"]
    if username:
        keys.append(f"user:{username.strip().lower()[:USERNAME_MAX_LEN]}")
    with _guard_lock:
        remaining = 0.0
        for key in keys:
            until = _locked_until.get(key, 0.0)
            if until > now:
                remaining = max(remaining, until - now)
            elif until:
                _locked_until.pop(key, None)
    return int(remaining) + (1 if remaining else 0)


def record_failure(ip: str, username: str = "", *, count_user: bool = True) -> tuple[bool, int]:
    """Record a failed login. Returns (lock_just_triggered, recent_failure_count)."""
    max_attempts, lock_seconds = _limit()
    now = time.time()
    keys = [f"ip:{ip}"]
    if count_user and username:
        keys.append(f"user:{username.strip().lower()[:USERNAME_MAX_LEN]}")
    triggered = False
    highest = 0
    with _guard_lock:
        _global_failures.append(now)
        while _global_failures and now - _global_failures[0] > GLOBAL_FAIL_WINDOW:
            _global_failures.popleft()
        if len(_failures) > 500 or len(_locked_until) > 500:
            _cleanup_locked(now, max(lock_seconds, 600))
        for key in keys:
            q = _failures.setdefault(key, deque())
            q.append(now)
            _prune(key, now, max(lock_seconds, 600))
            count = len(q)
            highest = max(highest, count)
            if count >= max_attempts:
                if _locked_until.get(key, 0.0) <= now:
                    triggered = True
                _locked_until[key] = now + lock_seconds
                q.clear()
    return triggered, highest


def reset_failures(ip: str, username: str = "") -> None:
    keys = [f"ip:{ip}"]
    if username:
        keys.append(f"user:{username.strip().lower()[:USERNAME_MAX_LEN]}")
    with _guard_lock:
        for key in keys:
            _failures.pop(key, None)
            _locked_until.pop(key, None)


# ---------------------------------------------------------------------------
# Origin / CSRF assistance
# ---------------------------------------------------------------------------


def _authority(url_or_host: str) -> str:
    raw = (url_or_host or "").strip()
    if not raw:
        return ""
    parsed = urlsplit(raw if "://" in raw else f"//{raw}")
    return (parsed.netloc or "").lower().rstrip(".")


def _host_name(url_or_host: str) -> str:
    """Hostname only: no scheme, port, userinfo, path or trailing dot."""
    raw = (url_or_host or "").strip()
    if not raw:
        return ""
    parsed = urlsplit(raw if "://" in raw else f"//{raw}")
    return (parsed.hostname or "").lower().rstrip(".")


def _same_site_host(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b:
        return True
    # Treat www.example.com and example.com as the same site.
    return a.removeprefix("www.") == b.removeprefix("www.")


def origin_allowed(request) -> bool:
    """Reject cross-site state-changing requests when the browser supplies Origin/Referer."""
    # Modern browsers label the relationship explicitly; a cross-site fetch/form is
    # always rejected even if Origin/Referer are stripped or set to null.
    sec_fetch = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if sec_fetch == "cross-site":
        return False
    origin = request.headers.get("origin") or ""
    referer = request.headers.get("referer") or ""
    source = origin or referer
    if not source:
        return True
    if source.strip().lower() == "null":
        # Some mobile browsers / privacy modes send Origin: null without a Referer
        # on same-site form posts. Authenticated state-changing routes stay protected
        # by the per-session CSRF token, and Sec-Fetch-Site: cross-site is still blocked.
        return True
    source_host = _host_name(source)
    candidates = [
        _host_name(request.headers.get("host") or ""),
        _host_name(request.headers.get("x-forwarded-host") or ""),
    ]
    webhook_host = _host_name(settings.webhook_url or "")
    if webhook_host:
        candidates.append(webhook_host)
    if not source_host:
        return False
    return any(_same_site_host(source_host, c) for c in candidates if c)


def origin_debug(request) -> str:
    return (
        f"origin={request.headers.get('origin', '')!r} "
        f"referer={request.headers.get('referer', '')!r} "
        f"host={request.headers.get('host', '')!r} "
        f"xfh={request.headers.get('x-forwarded-host', '')!r}"
    )


# ---------------------------------------------------------------------------
# Security headers
# ---------------------------------------------------------------------------

CSP = (
    "default-src 'self'; "
    "img-src 'self' data:; "
    "style-src 'self'; "
    "script-src 'self'; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)


def apply_security_headers(response, path: str = "/") -> None:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
    )
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    response.headers.setdefault("Origin-Agent-Cluster", "?1")
    response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
    response.headers.setdefault("Content-Security-Policy", CSP)
    if settings.is_production:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    if path.startswith("/admin"):
        response.headers.setdefault("Cache-Control", "no-store, max-age=0")
        response.headers.setdefault("Pragma", "no-cache")
