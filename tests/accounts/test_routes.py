from base64 import b64decode

import anyio
import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from itsdangerous import TimestampSigner
from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import LoginThrottle, User
from app.settings import Settings
from tests.accounts.conftest import csrf, login, signup


@pytest.mark.anyio
async def test_signup_login_rotation_profile_password_and_logout(
    account_client: AsyncClient,
    account_app: FastAPI,
) -> None:
    assert (await signup(account_client, "alice", "pw-Alice-2026!")).status_code == 303
    duplicate = await signup(account_client, " ALICE ", "pw-Alice-2026!")
    assert duplicate.status_code == 422

    cookie_name = Settings().session_cookie_name
    pre_login_cookie = account_client.cookies.get(cookie_name)
    assert pre_login_cookie is not None
    assert (await login(account_client, "Alice", "pw-Alice-2026!")).status_code == 303
    first_login_cookie = account_client.cookies.get(cookie_name)
    assert first_login_cookie is not None
    assert first_login_cookie != pre_login_cookie

    transport = ASGITransport(app=account_app, client=("127.0.0.1", 50001))
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        follow_redirects=False,
    ) as copied:
        copied.cookies.set(cookie_name, pre_login_cookie)
        assert (await copied.get("/mypage")).status_code == 401

    token = await csrf(account_client, "/mypage")
    bio_response = await account_client.post(
        "/mypage",
        data={"bio": "  동네 책을 나눕니다.  ", "csrf_token": token},
    )
    assert bio_response.status_code == 303
    public = await account_client.get("/users/ALICE")
    assert public.status_code == 200
    assert "alice" in public.text
    assert "동네 책을 나눕니다." in public.text
    for private_field in ("balance", "is_staff", "session_version", "password_hash"):
        assert private_field not in public.text

    old_cookie = account_client.cookies.get(cookie_name)
    assert old_cookie is not None
    token = await csrf(account_client, "/mypage/password")
    changed = await account_client.post(
        "/mypage/password",
        data={
            "current_password": "pw-Alice-2026!",
            "new_password": "pw-Alice-New-2026!",
            "csrf_token": token,
        },
    )
    assert changed.status_code == 303
    assert (await account_client.get("/mypage")).status_code == 200

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        follow_redirects=False,
    ) as stale:
        stale.cookies.set(cookie_name, old_cookie)
        assert (await stale.get("/mypage")).status_code == 401

    token = await csrf(account_client, "/mypage")
    logout = await account_client.post("/logout", data={"csrf_token": token})
    assert logout.status_code == 303
    assert (await account_client.get("/mypage")).status_code == 401
    assert (await login(account_client, "alice", "pw-Alice-2026!")).status_code == 401
    assert (
        await login(account_client, "alice", "pw-Alice-New-2026!")
    ).status_code == 303


@pytest.mark.anyio
async def test_generic_failure_throttle_forwarded_headers_and_csrf_state(
    account_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    assert (await signup(account_client, "alice", "pw-Alice-2026!")).status_code == 303
    unknown = await login(
        account_client,
        "nobody",
        "pw-Wrong-2026!",
    )
    wrong = await login(account_client, "alice", "pw-Wrong-2026!")
    assert unknown.status_code == wrong.status_code == 401
    assert "아이디 또는 비밀번호를 확인해 주세요." in unknown.text
    assert "아이디 또는 비밀번호를 확인해 주세요." in wrong.text

    for attempt in range(6):
        response = await login(
            account_client,
            "alice",
            "pw-Wrong-2026!",
            headers={"X-Forwarded-For": f"203.0.113.{attempt}"},
        )
        assert response.status_code == 401

    async with session_factory() as session:
        throttles = list((await session.scalars(select(LoginThrottle))).all())
        alice_throttle = next(row for row in throttles if row.failure_count == 5)
        assert alice_throttle.failure_count == 5

    assert (await login(account_client, "alice", "pw-Alice-2026!")).status_code == 401

    assert (
        await signup(
            account_client,
            "bob",
            "pw-Bobby-2026!",
        )
    ).status_code == 303
    assert (
        await login(
            account_client,
            "bob",
            "pw-Bobby-2026!",
        )
    ).status_code == 303
    page = await account_client.get("/mypage")
    assert "동네 책을 나눕니다." not in page.text
    csrf_less = await account_client.post("/mypage", data={"bio": "공격"})
    assert csrf_less.status_code == 403
    assert "공격" not in (await account_client.get("/mypage")).text
    token = await csrf(account_client, "/mypage")
    oversized = await account_client.post(
        "/mypage",
        data={"bio": "x" * 501, "csrf_token": token},
    )
    assert oversized.status_code == 422
    assert "x" * 501 not in (await account_client.get("/mypage")).text


@pytest.mark.anyio
async def test_cookie_minimization_inactive_denial_and_post_only_mutations(
    account_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    assert (await signup(account_client, "alice", "pw-Alice-2026!")).status_code == 303
    assert (await login(account_client, "alice", "pw-Alice-2026!")).status_code == 303
    cookie_name = Settings().session_cookie_name
    cookie = account_client.cookies.get(cookie_name)
    assert cookie is not None
    unsigned = TimestampSigner(
        Settings().secret_key.get_secret_value(),
    ).unsign(cookie)
    payload = TypeAdapter(dict[str, str | int]).validate_json(b64decode(unsigned))
    assert set(payload) == {"user_id", "session_version", "csrf_token"}
    serialized = str(payload)
    for forbidden in ("password", "balance", "staff", "bio", "alice"):
        assert forbidden not in serialized

    assert (await account_client.get("/logout")).status_code == 405
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.username == "alice"))
        assert user is not None
        user.is_active = False
        await session.commit()
    assert (await account_client.get("/mypage")).status_code == 403
    assert (await account_client.get("/users/alice")).status_code == 404
    inactive_login = await login(
        account_client,
        "alice",
        "pw-Alice-2026!",
    )
    assert inactive_login.status_code == 401
    assert "아이디 또는 비밀번호를 확인해 주세요." in inactive_login.text


@pytest.mark.anyio
async def test_concurrent_logins_get_distinct_versions_and_only_one_survives(
    account_client: AsyncClient,
    account_app: FastAPI,
) -> None:
    assert (await signup(account_client, "alice", "pw-Alice-2026!")).status_code == 303
    clients = (
        AsyncClient(
            transport=ASGITransport(
                app=account_app,
                client=("127.0.0.1", 51001),
            ),
            base_url="http://test",
            follow_redirects=False,
        ),
        AsyncClient(
            transport=ASGITransport(
                app=account_app,
                client=("127.0.0.1", 51002),
            ),
            base_url="http://test",
            follow_redirects=False,
        ),
    )
    results: list[int] = []

    async def concurrent_login(client: AsyncClient) -> None:
        response = await login(client, "alice", "pw-Alice-2026!")
        results.append(response.status_code)

    async with clients[0], clients[1]:
        async with anyio.create_task_group() as tasks:
            _ = tasks.start_soon(concurrent_login, clients[0])
            _ = tasks.start_soon(concurrent_login, clients[1])
        assert results == [303, 303]
        cookie_name = Settings().session_cookie_name
        cookies = [client.cookies.get(cookie_name) for client in clients]
        assert None not in cookies
        assert cookies[0] != cookies[1]
        protected = [(await client.get("/mypage")).status_code for client in clients]
        assert sorted(protected) == [200, 401]
