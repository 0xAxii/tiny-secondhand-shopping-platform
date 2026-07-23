from base64 import b64decode

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from itsdangerous import TimestampSigner
from pwdlib import PasswordHash
from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import LoginThrottle, User
from app.settings import Settings
from tests.accounts.conftest import csrf, login, signup


def session_state(client: AsyncClient) -> dict[str, str | int]:
    settings = Settings()
    cookie = client.cookies.get(settings.session_cookie_name)
    assert cookie is not None
    unsigned = TimestampSigner(
        settings.secret_key.get_secret_value(),
    ).unsign(cookie)
    return TypeAdapter(dict[str, str | int]).validate_json(b64decode(unsigned))


@pytest.mark.anyio
@pytest.mark.parametrize("length", [129, 200_003])
async def test_signup_rejects_oversized_password_before_hash_or_state_change(
    account_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
    length: int,
) -> None:
    token = await csrf(account_client, "/signup")
    session_before = session_state(account_client)
    hash_lengths: list[int] = []

    def record_hash(
        _hasher: PasswordHash,
        password: str | bytes,
        *,
        salt: bytes | None = None,
    ) -> str:
        del salt
        hash_lengths.append(len(password))
        return "$argon2id$v=19$m=65536,t=3,p=4$invalid$invalid"

    monkeypatch.setattr(PasswordHash, "hash", record_hash)
    oversized = "Aa1!" + ("x" * (length - 4))

    response = await account_client.post(
        "/signup",
        data={"username": "alice", "password": oversized, "csrf_token": token},
    )

    assert response.status_code == 422
    assert "비밀번호 정책을 확인해 주세요." in response.text
    assert hash_lengths == []
    assert session_state(account_client) == session_before
    async with session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(User)) == 0


@pytest.mark.anyio
@pytest.mark.parametrize("length", [129, 200_003])
async def test_password_change_rejects_oversized_new_password_before_crypto_or_state(
    account_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
    length: int,
) -> None:
    credential = "pw-Alice-2026!"
    assert (await signup(account_client, "alice", credential)).status_code == 303
    assert (await login(account_client, "alice", credential)).status_code == 303
    token = await csrf(account_client, "/mypage/password")
    session_before = session_state(account_client)
    async with session_factory() as session:
        user_before = await session.scalar(select(User).where(User.username == "alice"))
        assert user_before is not None
        password_hash_before = user_before.password_hash
        version_before = user_before.session_version

    verify_lengths: list[int] = []
    hash_lengths: list[int] = []
    original_verify = PasswordHash.verify

    def record_verify(
        hasher: PasswordHash,
        password: str | bytes,
        password_hash: str | bytes,
    ) -> bool:
        verify_lengths.append(len(password))
        return original_verify(hasher, password, password_hash)

    def record_hash(
        _hasher: PasswordHash,
        password: str | bytes,
        *,
        salt: bytes | None = None,
    ) -> str:
        del salt
        hash_lengths.append(len(password))
        return password_hash_before

    monkeypatch.setattr(PasswordHash, "verify", record_verify)
    monkeypatch.setattr(PasswordHash, "hash", record_hash)
    oversized = "Aa1!" + ("x" * (length - 4))

    response = await account_client.post(
        "/mypage/password",
        data={
            "current_password": credential,
            "new_password": oversized,
            "csrf_token": token,
        },
    )

    assert response.status_code == 422
    assert "입력값을 다시 확인해 주세요." in response.text
    assert verify_lengths == []
    assert hash_lengths == []
    assert session_state(account_client) == session_before
    async with session_factory() as session:
        user_after = await session.scalar(select(User).where(User.username == "alice"))
        assert user_after is not None
        assert user_after.password_hash == password_hash_before
        assert user_after.session_version == version_before


@pytest.mark.anyio
async def test_login_and_current_password_reject_129_chars_before_verification(
    account_client: AsyncClient,
    account_app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    credential = "pw-Alice-2026!"
    oversized = "Aa1!" + ("x" * 125)
    assert (await signup(account_client, "alice", credential)).status_code == 303
    assert (await login(account_client, "alice", credential)).status_code == 303
    session_before = session_state(account_client)
    verify_lengths: list[int] = []

    def record_verify(
        _hasher: PasswordHash,
        password: str | bytes,
        _password_hash: str | bytes,
    ) -> bool:
        verify_lengths.append(len(password))
        return False

    def record_verify_and_update(
        _hasher: PasswordHash,
        password: str | bytes,
        _password_hash: str | bytes,
    ) -> tuple[bool, str | None]:
        verify_lengths.append(len(password))
        return False, None

    monkeypatch.setattr(PasswordHash, "verify", record_verify)
    monkeypatch.setattr(PasswordHash, "verify_and_update", record_verify_and_update)
    password_token = await csrf(account_client, "/mypage/password")
    password_response = await account_client.post(
        "/mypage/password",
        data={
            "current_password": oversized,
            "new_password": "pw-Alice-New-2026!",
            "csrf_token": password_token,
        },
    )
    transport = ASGITransport(app=account_app, client=("127.0.0.1", 52001))
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        follow_redirects=False,
    ) as isolated:
        login_response = await login(isolated, "alice", oversized)

    assert password_response.status_code == 422
    assert "입력값을 다시 확인해 주세요." in password_response.text
    assert login_response.status_code == 401
    assert "아이디 또는 비밀번호를 확인해 주세요." in login_response.text
    assert verify_lengths == []
    assert session_state(account_client) == session_before
    async with session_factory() as session:
        assert list((await session.scalars(select(LoginThrottle))).all()) == []
