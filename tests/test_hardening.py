"""Regression tests for remote-config hardening (IP spoofing, input caps, throttling)."""
from starlette.requests import Request


def _req(headers: dict, client=("10.0.0.1", 1234)) -> Request:
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/admin/login",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": client,
        "scheme": "https",
        "server": ("darkcarxen.nl", 443),
        "query_string": b"",
    }
    return Request(scope)


def test_client_ip_uses_only_proxy_appended_value():
    from app.core.web_security import client_ip

    forged = _req(
        {
            "x-forwarded-for": "1.1.1.1, 203.0.113.9",
            "cf-connecting-ip": "9.9.9.9",
            "x-real-ip": "8.8.8.8",
        }
    )
    assert client_ip(forged) == "203.0.113.9"

    spoof_only = _req({"cf-connecting-ip": "9.9.9.9", "x-real-ip": "8.8.8.8"})
    assert client_ip(spoof_only) == "10.0.0.1"


def test_username_is_capped_and_validated():
    from app.core.web_security import sanitize_username

    assert sanitize_username("KIDDOCARL") == ("KIDDOCARL", True)
    name, ok = sanitize_username("a" * 500)
    assert not ok and len(name) <= 64
    assert sanitize_username("")[1] is False
    assert sanitize_username("two words")[1] is False


def test_lockout_triggers_and_resets():
    from app.core.web_security import locked_seconds, record_failure, reset_failures

    ip, user = "198.51.100.77", "lockout-test-user"
    reset_failures(ip, user)
    for _ in range(4):
        triggered, _ = record_failure(ip, user)
        assert triggered is False
    triggered, _ = record_failure(ip, user)
    assert triggered is True
    assert locked_seconds(ip, user) > 0
    reset_failures(ip, user)
    assert locked_seconds(ip, user) == 0
