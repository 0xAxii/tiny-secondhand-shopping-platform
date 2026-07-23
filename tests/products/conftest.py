import re
from collections.abc import AsyncIterator
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import get_session
from app.main import create_app

TOKEN_PATTERN = re.compile(r'name="csrf_token" value="([^"]+)"')


@pytest.fixture
def media_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "media"
    monkeypatch.setenv("APP_MEDIA_DIRECTORY", str(directory))
    return directory


@pytest.fixture
def product_app(
    session_factory: async_sessionmaker[AsyncSession],
    media_dir: Path,
) -> FastAPI:
    _ = media_dir
    application = create_app()

    async def test_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    application.dependency_overrides[get_session] = test_session
    return application


@pytest.fixture
async def product_client(product_app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=product_app, client=("127.0.0.1", 51000)),
        base_url="http://test",
        follow_redirects=False,
    ) as client:
        yield client


def png_bytes(width: int = 2, height: int = 2) -> bytes:
    output = BytesIO()
    Image.new("RGB", (width, height), "green").save(output, "PNG")
    return output.getvalue()


async def csrf(client: AsyncClient, path: str) -> str:
    response = await client.get(path)
    match = TOKEN_PATTERN.search(response.text)
    assert response.status_code == 200
    assert match is not None
    return match.group(1)


async def signup_and_login(client: AsyncClient, username: str) -> None:
    token = await csrf(client, "/signup")
    response = await client.post(
        "/signup",
        data={
            "username": username,
            "password": f"pw-{username.title()}-2026!",
            "csrf_token": token,
        },
    )
    assert response.status_code == 303
    token = await csrf(client, "/login")
    response = await client.post(
        "/login",
        data={
            "username": username,
            "password": f"pw-{username.title()}-2026!",
            "csrf_token": token,
        },
    )
    assert response.status_code == 303


async def create_product(
    client: AsyncClient,
    *,
    name: str = "기계식 키보드",
    photo: bytes | None = None,
) -> int:
    token = await csrf(client, "/products/new")
    response = await client.post(
        "/products/new",
        data={
            "name": name,
            "description": "조용한 적축 키보드입니다.",
            "point_price": "35000",
            "csrf_token": token,
        },
        files={"photo": ("ignored.jpg", photo or png_bytes(), "text/plain")},
    )
    assert response.status_code == 303
    return int(response.headers["location"].rsplit("/", 1)[1])
