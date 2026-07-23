import re
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import get_session
from app.main import create_app

TOKEN = re.compile(r'name="csrf_token" value="([^"]+)"')


@pytest.fixture
def chat_app(session_factory: async_sessionmaker[AsyncSession]) -> FastAPI:
    application = create_app()

    async def override() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    application.dependency_overrides[get_session] = override
    return application


@pytest.fixture
async def chat_client(chat_app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=chat_app, client=("127.0.0.1", 50001))
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        follow_redirects=False,
    ) as client:
        yield client


async def csrf(client: AsyncClient, path: str = "/signup") -> str:
    response = await client.get(path)
    match = TOKEN.search(response.text)
    assert response.status_code == 200
    assert match is not None
    return match.group(1)


async def signup(client: AsyncClient, username: str) -> None:
    token = await csrf(client)
    response = await client.post(
        "/signup",
        data={
            "username": username,
            "password": "Strong!Password123",
            "csrf_token": token,
        },
    )
    assert response.status_code == 303


async def login(client: AsyncClient, username: str) -> None:
    token = await csrf(client, "/login")
    response = await client.post(
        "/login",
        data={
            "username": username,
            "password": "Strong!Password123",
            "csrf_token": token,
        },
    )
    assert response.status_code == 303
