"""Application configuration loaded from environment variables / .env file."""
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    # --- Bot ---
    bot_token: str = ""
    bot_username: str = ""
    bot_mode: str = "polling"  # polling | webhook
    webhook_url: str = ""
    webhook_secret: str = "change-me-webhook-secret"

    # --- Admins ---
    admin_id: int | None = None
    admin_ids: str = ""  # comma separated extra admin ids
    support_admin_id: int | None = None
    # Comma-separated Telegram IDs that receive web-panel security alerts.
    # Empty = every admin in ADMIN_ID / ADMIN_IDS.
    alert_admin_ids: str = ""

    # --- Channels ---
    private_channel_id: int | None = None
    private_channel_invite_link: str = ""
    public_channel_id: int | None = None
    public_channel_link: str = ""

    # --- Infrastructure ---
    database_url: str = "postgresql+asyncpg://bot_user:change-me-db-password@postgres:5432/telegram_bot"
    # Empty REDIS_URL = in-memory FSM storage (fine for a single app instance).
    redis_url: str = ""
    webapp_host: str = "0.0.0.0"
    webapp_port: int = 8000

    # --- Web admin auth ---
    admin_username: str = "admin"
    admin_password: str = ""
    admin_password_hash: str = ""
    secret_key: str = "change-me-long-random-secret"

    # --- Runtime ---
    environment: str = "production"
    maintenance_mode: bool = False
    referral_reward_points: int = 1
    log_level: str = "INFO"

    @field_validator(
        "admin_id",
        "support_admin_id",
        "private_channel_id",
        "public_channel_id",
        mode="before",
    )
    @classmethod
    def _blank_optional_int_to_none(cls, value):
        # Empty values in .env files (e.g. SUPPORT_ADMIN_ID=) must not crash startup.
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    # --- Web admin security ---
    # Send a Telegram alert to ADMIN_ID/ADMIN_IDS on every panel login (and lockouts).
    login_alerts_enabled: bool = True
    # Max failed login attempts before a temporary IP/username lockout.
    login_max_attempts: int = 5
    login_lock_seconds: int = 900

    def model_post_init(self, __context) -> None:
        # Accept Railway/Heroku style postgres URLs (postgres:// or postgresql://)
        # and convert them to SQLAlchemy asyncpg format with SSL when public.
        url = self.database_url
        # Strip whitespace/newlines/quotes that sneaking into platform env vars
        # (e.g. pasted values in Railway) — asyncpg treats them as part of the
        # database name and fails with "database ... does not exist".
        url = url.strip().strip("'\"").strip()
        if url:
            if url.startswith("postgres://") or url.startswith("postgresql://"):
                url = url.replace("postgres://", "postgresql+asyncpg://", 1)
                if url.startswith("postgresql://"):
                    url = "postgresql+asyncpg://" + url[len("postgresql://"):]
            # SSL for public hosts is applied in _pg_connect_args (asyncpg uses
            # an `ssl` connect arg, not an `sslmode` URL query parameter).
            self.database_url = url

    @property
    def admin_id_list(self) -> list[int]:
        ids: list[int] = []
        if self.admin_id is not None:
            ids.append(self.admin_id)
        for part in self.admin_ids.replace(";", ",").split(","):
            part = part.strip()
            if part.isdigit():
                value = int(part)
                if value not in ids:
                    ids.append(value)
        return ids

    @property
    def alert_id_list(self) -> list[int]:
        """Telegram IDs for security alerts: ALERT_ADMIN_IDS if set, else admins."""
        ids: list[int] = []
        for part in self.alert_admin_ids.replace(";", ",").split(","):
            part = part.strip()
            if part.isdigit():
                value = int(part)
                if value not in ids:
                    ids.append(value)
        return ids if ids else self.admin_id_list

    @property
    def support_target_id(self) -> int | None:
        return self.support_admin_id or (self.admin_id_list[0] if self.admin_id_list else None)

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    def validate_bot_runtime(self) -> list[str]:
        """Return a list of configuration problems that prevent the bot from running."""
        errors: list[str] = []
        if not self.bot_token:
            errors.append("BOT_TOKEN is not set")
        if not self.private_channel_id:
            errors.append("PRIVATE_CHANNEL_ID is not set - channel verification is mandatory")
        if not self.admin_id_list:
            errors.append("Neither ADMIN_ID nor ADMIN_IDS is configured")
        return errors


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
