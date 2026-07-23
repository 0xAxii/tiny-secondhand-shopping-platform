import re
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import get_session
from app.main import create_app

TOKEN_PATTERN = re.compile(r'name="csrf_token" value="([^"]+)"')


@pytest.fixture
def moderation_app(
    session_factory: async_sessionmaker[AsyncSession],
) -> FastAPI:
    app = create_app()

    async def test_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    return app


@pytest.fixture
async def moderation_client(
    moderation_app: FastAPI,
) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=moderation_app, client=("127.0.0.1", 53000)),
        base_url="http://test",
        follow_redirects=False,
    ) as client:
        yield client


async def csrf(client: AsyncClient, path: str) -> str:
    response = await client.get(path)
    match = TOKEN_PATTERN.search(response.text)
    assert response.status_code == 200
    assert match is not None
    return match.group(1)


async def signup_login(
    client: AsyncClient,
    username: str,
) -> None:
    password = "Correct-horse-battery-staple-9"
    signup_token = await csrf(client, "/signup")
    response = await client.post(
        "/signup",
        data={
            "username": username,
            "password": password,
            "csrf_token": signup_token,
        },
    )
    assert response.status_code == 303
    login_token = await csrf(client, "/login")
    response = await client.post(
        "/login",
        data={
            "username": username,
            "password": password,
            "csrf_token": login_token,
        },
    )
    assert response.status_code == 303
