from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.db import make_engine, make_session_factory
from app.models import Base, User
from app.settings import Settings


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def db_engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    settings = Settings.model_validate(
        {"database_url": f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"},
    )
    engine = make_engine(settings)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
def session_factory(
    db_engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    return make_session_factory(db_engine)


@pytest.fixture
async def db_session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        yield session
        await session.rollback()


@dataclass(frozen=True, slots=True)
class UserFactory:
    session: AsyncSession

    async def create(
        self,
        username: str = "alice",
        *,
        active: bool = True,
    ) -> User:
        user = User(
            username=username,
            password_hash="$argon2id$v=19$m=65536,t=3,p=4$test$hash",
            is_active=active,
        )
        self.session.add(user)
        await self.session.flush()
        return user


@pytest.fixture
def user_factory(db_session: AsyncSession) -> UserFactory:
    return UserFactory(db_session)
