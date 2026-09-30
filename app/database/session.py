"""Async engine and session factory."""
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings


def _pg_connect_args(url: str) -> dict:
    """Connection args for pooled Postgres providers (Supabase, Railway)."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    port = parts.port or 5432
    connect_args: dict = {}
    # Supabase pooler (PgBouncer) breaks with prepared statement caching.
    # The transaction pooler listens on 6543; session pooler on 5432 at
    # *.pooler.supabase.com. Disabling the cache is safe in both cases.
    if host.endswith("pooler.supabase.com") or port == 6543 or host.endswith("supabase.co"):
        connect_args["statement_cache_size"] = 0
    # asyncpg expects `ssl` as a connect argument (not an `sslmode` URL param).
    # Public hosts must use TLS; local/internal hosts stay plain.
    if host not in ("localhost", "127.0.0.1", "::1", "postgres") and "railway.internal" not in host:
        connect_args["ssl"] = "require"
    return connect_args


def create_engine() -> AsyncEngine:
    kwargs: dict = {"pool_pre_ping": True, "echo": False}
    if settings.database_url.startswith("postgresql"):
        kwargs.update({"pool_size": 10, "max_overflow": 20})
        connect_args = _pg_connect_args(settings.database_url)
        if connect_args:
            kwargs["connect_args"] = connect_args
    return create_async_engine(settings.database_url, **kwargs)


engine = create_engine()
session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def dispose_engine() -> None:
    await engine.dispose()
