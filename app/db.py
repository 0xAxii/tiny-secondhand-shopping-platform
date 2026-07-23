"""Async database engine and request-scoped session dependency."""

from collections.abc import AsyncIterator
from contextlib import closing
from typing import Final

from sqlalchemy import event
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import ConnectionPoolEntry

from app.settings import SQLITE_PREFIX, Settings

SQLITE_TIMEOUT_SECONDS: Final = 30


def make_engine(settings: Settings) -> AsyncEngine:
    """Build an engine without opening a database connection."""
    if settings.database_url.startswith(SQLITE_PREFIX):
        engine = create_async_engine(
            settings.database_url,
            connect_args={"timeout": SQLITE_TIMEOUT_SECONDS},
            pool_pre_ping=True,
        )

        def set_sqlite_pragmas(
            connection: DBAPIConnection,
            _record: ConnectionPoolEntry,
        ) -> None:
            with closing(connection.cursor()) as cursor:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA busy_timeout=30000")

        event.listen(engine.sync_engine, "connect", set_sqlite_pragmas)
        return engine
    return create_async_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
    )


def make_session_factory(
    engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    """Create sessions that never trigger implicit post-commit refreshes."""
    return async_sessionmaker(engine, expire_on_commit=False)


ENGINE: Final = make_engine(Settings())
SESSION_FACTORY: Final = make_session_factory(ENGINE)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Yield one owned session per request."""
    async with SESSION_FACTORY() as session:
        yield session
