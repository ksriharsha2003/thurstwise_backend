from typing import AsyncGenerator

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings

# Hosted Postgres URLs (Neon) arrive in libpq format:
#   postgresql://...?sslmode=require&channel_binding=require
# asyncpg and psycopg2 disagree on those params, so normalize per driver
# instead of requiring users to hand-edit the connection string.


def asyncpg_url(url_str: str) -> str:
    """App-runtime URL: asyncpg driver, ssl= param, no libpq-only params."""
    url = make_url(url_str.strip().strip("'\""))
    query = dict(url.query)
    query.pop("channel_binding", None)  # libpq-only; asyncpg rejects it
    sslmode = query.pop("sslmode", None)
    if sslmode and "ssl" not in query:
        query["ssl"] = sslmode
    url = url.set(drivername="postgresql+asyncpg", query=query)
    return url.render_as_string(hide_password=False)


def sync_migration_url(url_str: str) -> str:
    """Alembic URL: psycopg2 driver, sslmode= param."""
    url = make_url(url_str.strip().strip("'\""))
    query = dict(url.query)
    ssl = query.pop("ssl", None)
    if ssl and "sslmode" not in query:
        # asyncpg accepts booleans; libpq wants a mode name
        query["sslmode"] = "require" if ssl in ("true", "True", "1") else ssl
    url = url.set(drivername="postgresql", query=query)
    return url.render_as_string(hide_password=False)


engine = create_async_engine(
    asyncpg_url(settings.database_url),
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
