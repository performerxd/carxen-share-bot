"""Async engine and session factory."""
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings


def create_engine() -> AsyncEngine:
    kwargs: dict = {"pool_pre_ping": True, "echo": False}
    if settings.database_url.startswith("postgresql"):
        kwargs.update({"pool_size": 10, "max_overflow": 20})
    return create_async_engine(settings.database_url, **kwargs)


engine = create_engine()
session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def dispose_engine() -> None:
    await engine.dispose()
