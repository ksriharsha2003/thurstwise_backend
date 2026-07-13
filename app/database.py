from typing import AsyncGenerator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings


def _asyncpg_safe_url(url: str) -> str:
    """Drop libpq-only query params (Neon's default URLs include
    channel_binding=require) that asyncpg's connect() rejects."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k != "channel_binding"]
    return urlunsplit(parts._replace(query=urlencode(query)))


engine = create_async_engine(
    _asyncpg_safe_url(settings.database_url),
    echo=settings.environment == "development",
    pool_pre_ping=True,
    # Serverless Postgres (Neon) suspends compute when idle, killing pooled
    # connections; recycle them proactively so requests never inherit one.
    pool_recycle=300,
    pool_size=5,
    max_overflow=5,
)

AsyncSessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
