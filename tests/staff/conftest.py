import re
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from pwdlib import PasswordHash
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import get_session
from app.main import create_app
from app.models import User

TOKEN = re.compile(r'name="csrf_token" value="([^"]+)"')
PASSWORD = "Staff-pass-2026!"


@pytest.fixture
def staff_app(
    session_factory: async_sessionmaker[AsyncSession],
) -> FastAPI:
    app = create_app()

    async def test_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    return app


@pytest.fixture
async def staff_client(staff_app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=staff_app, client=("127.0.0.1", 54000)),
        base_url="http://test",
        follow_redirects=False,
    ) as client:
        yield client


async def create_user(
    session_factory: async_sessionmaker[AsyncSession],
    username: str,
    *,
    staff: bool = False,
    active: bool = True,
) -> User:
    async with session_factory() as session:
        user = User(
            username=username,
            password_hash=PasswordHash.recommended().hash(PASSWORD),
            is_staff=staff,
            is_active=active,
        )
        session.add(user)
        await session.commit()
        return user


async def login(
    client: AsyncClient,
    username: str,
    *,
    staff_page: bool = True,
) -> str:
    response = await client.get("/login")
    match = TOKEN.search(response.text)
    assert match is not None
    response = await client.post(
        "/login",
        data={
            "username": username,
            "password": PASSWORD,
            "csrf_token": match.group(1),
        },
    )
    assert response.status_code == 303
    if not staff_page:
        return ""
    response = await client.get("/staff/users")
    match = TOKEN.search(response.text)
    if match is None:
        response = await client.get("/mypage")
        match = TOKEN.search(response.text)
    assert match is not None
    return match.group(1)
