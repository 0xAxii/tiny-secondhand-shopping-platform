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
def ledger_app(
    session_factory: async_sessionmaker[AsyncSession],
) -> FastAPI:
    app = create_app()

    async def test_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    return app


@pytest.fixture
async def ledger_client(ledger_app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=ledger_app, client=("127.0.0.1", 52000)),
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
    password: str,
) -> None:
    signup_token = await csrf(client, "/signup")
    assert (
        await client.post(
            "/signup",
            data={
                "username": username,
                "password": password,
                "csrf_token": signup_token,
            },
        )
    ).status_code == 303
    login_token = await csrf(client, "/login")
    assert (
        await client.post(
            "/login",
            data={
                "username": username,
                "password": password,
                "csrf_token": login_token,
            },
        )
    ).status_code == 303
