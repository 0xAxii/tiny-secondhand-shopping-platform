from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import get_session
from app.main import create_app


@pytest.fixture
def integrated_app(
    session_factory: async_sessionmaker[AsyncSession],
) -> FastAPI:
    application = create_app()

    async def test_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    application.dependency_overrides[get_session] = test_session
    return application


@pytest.fixture
async def integrated_client(
    integrated_app: FastAPI,
) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=integrated_app, client=("127.0.0.1", 55000)),
        base_url="http://test",
        follow_redirects=False,
    ) as client:
        yield client
