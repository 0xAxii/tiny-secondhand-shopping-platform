import re

import pytest
from httpx2 import AsyncClient
from pwdlib import PasswordHash
from pydantic import TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import User

CSRF = re.compile(r'name="csrf_token" value="([^"]+)"')
PASSWORD = "Task11-pass-2026!"
JSON_ERROR = TypeAdapter(dict[str, str])
pytestmark = pytest.mark.anyio


async def _login(client: AsyncClient, username: str) -> None:
    page = await client.get("/login")
    token = CSRF.search(page.text)
    assert token is not None
    response = await client.post(
        "/login",
        data={
            "username": username,
            "password": PASSWORD,
            "csrf_token": token.group(1),
        },
    )
    assert response.status_code == 303


async def _create_user(
    session_factory: async_sessionmaker[AsyncSession],
    username: str,
    *,
    staff: bool = False,
    active: bool = True,
) -> None:
    async with session_factory() as session:
        session.add(
            User(
                username=username,
                password_hash=PasswordHash.recommended().hash(PASSWORD),
                is_staff=staff,
                is_active=active,
            ),
        )
        await session.commit()


async def test_browser_navigation_denials_render_controlled_korean_html(
    integrated_client: AsyncClient,
) -> None:
    unauthorized = await integrated_client.get(
        "/mypage",
        headers={"accept": "text/html"},
    )
    forbidden = await integrated_client.post(
        "/logout",
        headers={"accept": "text/html"},
    )
    missing = await integrated_client.get(
        "/not-a-route",
        headers={"accept": "text/html"},
    )

    assert [unauthorized.status_code, forbidden.status_code, missing.status_code] == [
        401,
        403,
        404,
    ]
    for response in (unauthorized, forbidden, missing):
        assert response.headers["content-type"].startswith("text/html")
        assert "요청" in response.text
        assert "느린장터" in response.text
        assert "Traceback" not in response.text


async def test_api_like_denials_remain_generic_json(
    integrated_client: AsyncClient,
) -> None:
    response = await integrated_client.get(
        "/mypage",
        headers={"accept": "application/json"},
    )

    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/json")
    assert set(JSON_ERROR.validate_json(response.content)) == {"detail"}
    assert "Traceback" not in response.text


async def test_shared_navigation_marks_current_route_for_each_role(
    integrated_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    anonymous = await integrated_client.get("/login")
    assert 'href="/login" aria-current="page"' in anonymous.text
    assert 'href="/chat/global"' not in anonymous.text

    await _create_user(session_factory, "alice")
    await _login(integrated_client, "alice")
    member = await integrated_client.get("/mypage")
    assert 'href="/mypage" aria-current="page"' in member.text
    assert 'href="/chat/global"' in member.text
    assert 'href="/staff/users"' not in member.text
    mine = await integrated_client.get("/products/mine")
    assert mine.text.count('aria-current="page"') == 1
    assert 'href="/products/mine" aria-current="page"' in mine.text

    integrated_client.cookies.clear()
    await _create_user(session_factory, "operator", staff=True)
    await _login(integrated_client, "operator")
    staff = await integrated_client.get("/staff/users")
    assert 'href="/staff/users" aria-current="page"' in staff.text
    assert 'href="/staff/users"' in staff.text
