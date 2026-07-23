import re
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import get_session
from app.main import create_app

TOKEN_PATTERN = re.compile(r'name="csrf_token" value="([^"]+)"')


@pytest.fixture
def account_app(
    session_factory: async_sessionmaker[AsyncSession],
) -> FastAPI:
    application = create_app()

    async def test_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    application.dependency_overrides[get_session] = test_session
    return application


@pytest.fixture
async def account_client(account_app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=account_app, client=("127.0.0.1", 50000))
    async with AsyncClient(
        transport=transport,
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


async def signup(
    client: AsyncClient,
    username: str,
    credential: str,
) -> Response:
    token = await csrf(client, "/signup")
    return await client.post(
        "/signup",
        data={"username": username, "password": credential, "csrf_token": token},
    )


async def login(
    client: AsyncClient,
    username: str,
    credential: str,
    *,
    headers: dict[str, str] | None = None,
) -> Response:
    token = await csrf(client, "/login")
    return await client.post(
        "/login",
        data={"username": username, "password": credential, "csrf_token": token},
        headers=headers,
    )
