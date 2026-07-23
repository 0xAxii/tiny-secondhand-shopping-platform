from datetime import UTC, datetime, timedelta

import pytest
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.accounts.schemas import LoginForm, SignupForm
from app.features.accounts.service import (
    GENERIC_LOGIN_ERROR,
    LoginDeniedError,
    UsernameUnavailableError,
    authenticate,
    create_user,
    throttle_key,
)
from app.models import LoginThrottle, User


@pytest.mark.anyio
async def test_create_user_hashes_password_and_enforces_normalized_uniqueness(
    db_session: AsyncSession,
) -> None:
    password = "pw-Alice-2026!"
    user = await create_user(
        db_session,
        SignupForm(username=" Alice ", password=password),
    )
    await db_session.commit()

    assert user.username == "alice"
    assert user.password_hash != password
    assert PasswordHash.recommended().verify(password, user.password_hash)
    with pytest.raises(UsernameUnavailableError, match="Username is unavailable"):
        _ = await create_user(
            db_session,
            SignupForm(username="ALICE", password="pw-Other-2026!"),
        )


def test_throttle_key_uses_normalized_username_and_trusted_peer_only() -> None:
    first = throttle_key(" Alice ", "127.0.0.1")
    assert first == throttle_key("alice", "127.0.0.1")
    assert first != throttle_key("alice", "127.0.0.2")
    assert len(first) == 64
    assert "alice" not in first


@pytest.mark.anyio
async def test_login_failures_are_generic_and_throttle_at_five(
    db_session: AsyncSession,
) -> None:
    now = datetime(2026, 7, 23, tzinfo=UTC)
    form = LoginForm(username="missing", password="pw-Wrong-2026!")

    messages: list[str] = []
    for _ in range(6):
        with pytest.raises(LoginDeniedError) as denied:
            _ = await authenticate(db_session, form, "127.0.0.1", now)
        messages.append(str(denied.value))
        await db_session.commit()

    row = await db_session.get(LoginThrottle, throttle_key("missing", "127.0.0.1"))
    assert row is not None
    assert row.failure_count == 5
    assert messages == [GENERIC_LOGIN_ERROR] * 6


@pytest.mark.anyio
async def test_throttle_expires_and_success_resets_it(
    db_session: AsyncSession,
) -> None:
    password = "pw-Alice-2026!"
    user = User(
        username="alice",
        password_hash=PasswordHash.recommended().hash(password),
    )
    db_session.add(user)
    await db_session.flush()
    old = datetime(2026, 7, 23, tzinfo=UTC) - timedelta(minutes=6)
    key = throttle_key("alice", "127.0.0.1")
    db_session.add(
        LoginThrottle(key_hash=key, failure_count=5, window_started_at=old),
    )
    await db_session.commit()

    authenticated = await authenticate(
        db_session,
        LoginForm(username="Alice", password=password),
        "127.0.0.1",
        datetime(2026, 7, 23, tzinfo=UTC),
    )
    await db_session.commit()

    assert authenticated.id == user.id
    assert (
        await db_session.scalar(
            select(LoginThrottle).where(LoginThrottle.key_hash == key),
        )
        is None
    )


@pytest.mark.anyio
async def test_successful_login_rehashes_outdated_argon2_parameters(
    db_session: AsyncSession,
) -> None:
    credential = "pw-Alice-2026!"
    legacy = PasswordHash((Argon2Hasher(time_cost=1, memory_cost=8192),))
    user = User(username="alice", password_hash=legacy.hash(credential))
    db_session.add(user)
    await db_session.commit()
    old_hash = user.password_hash

    authenticated = await authenticate(
        db_session,
        LoginForm(username="alice", password=credential),
        "127.0.0.1",
    )
    await db_session.commit()

    assert authenticated.password_hash != old_hash
    assert PasswordHash.recommended().verify(
        credential,
        authenticated.password_hash,
    )


@pytest.mark.anyio
async def test_success_before_limit_clears_the_failure_window(
    db_session: AsyncSession,
) -> None:
    credential = "pw-Alice-2026!"
    user = User(
        username="alice",
        password_hash=PasswordHash.recommended().hash(credential),
    )
    key = throttle_key("alice", "127.0.0.1")
    db_session.add_all(
        [
            user,
            LoginThrottle(
                key_hash=key,
                failure_count=4,
                window_started_at=datetime.now(UTC),
            ),
        ],
    )
    await db_session.commit()

    _ = await authenticate(
        db_session,
        LoginForm(username="alice", password=credential),
        "127.0.0.1",
    )
    await db_session.commit()

    assert await db_session.get(LoginThrottle, key) is None
