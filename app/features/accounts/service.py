"""Account persistence, password, and login-throttle operations."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Final, override

from pwdlib import PasswordHash
from sqlalchemy import case, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.accounts.schemas import LoginForm, SignupForm, normalize_username
from app.models import LoginThrottle, User

GENERIC_LOGIN_ERROR: Final = "아이디 또는 비밀번호를 확인해 주세요."
THROTTLE_LIMIT: Final = 5
THROTTLE_WINDOW: Final = timedelta(minutes=5)
DUMMY_HASH: Final = (
    "$argon2id$v=19$m=65536,t=3,p=4$c8sLPRq8G4puBy94ZvQw0w$"
    "KLkWv7wxbUAMKxpde3m5L0jwlEyiBQ5+UC1uC4Ic+1c"
)
USERNAME_UNAVAILABLE_MESSAGE: Final = "Username is unavailable"


class LoginDeniedError(Exception):
    """Generic authentication denial safe to render."""


class UsernameUnavailableError(Exception):
    """Normalized username already exists."""

    @override
    def __init__(self) -> None:
        """Create a safe duplicate-username error."""
        super().__init__(USERNAME_UNAVAILABLE_MESSAGE)


def throttle_key(username: str, peer_host: str) -> str:
    """Hash the normalized identity and trusted transport peer."""
    value = f"{normalize_username(username)}\0{peer_host}".encode()
    return sha256(value).hexdigest()


async def create_user(session: AsyncSession, form: SignupForm) -> User:
    """Persist one normalized user with an Argon2 password hash."""
    user = User(
        username=form.username,
        password_hash=PasswordHash.recommended().hash(form.password),
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as error:
        await session.rollback()
        raise UsernameUnavailableError from error
    return user


def _window_start(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


async def _register_failure(
    session: AsyncSession,
    key_hash: str,
    now: datetime,
) -> None:
    cutoff = now - THROTTLE_WINDOW
    result = await session.execute(
        update(LoginThrottle)
        .where(LoginThrottle.key_hash == key_hash)
        .values(
            failure_count=case(
                (LoginThrottle.window_started_at <= cutoff, 1),
                (
                    LoginThrottle.failure_count < THROTTLE_LIMIT,
                    LoginThrottle.failure_count + 1,
                ),
                else_=LoginThrottle.failure_count,
            ),
            window_started_at=case(
                (LoginThrottle.window_started_at <= cutoff, now),
                else_=LoginThrottle.window_started_at,
            ),
        )
        .returning(LoginThrottle.failure_count),
    )
    if result.scalar_one_or_none() is not None:
        return
    try:
        async with session.begin_nested():
            session.add(
                LoginThrottle(
                    key_hash=key_hash,
                    failure_count=1,
                    window_started_at=now,
                ),
            )
            await session.flush()
    except IntegrityError:
        _ = await session.execute(
            update(LoginThrottle)
            .where(LoginThrottle.key_hash == key_hash)
            .values(
                failure_count=case(
                    (
                        LoginThrottle.failure_count < THROTTLE_LIMIT,
                        LoginThrottle.failure_count + 1,
                    ),
                    else_=LoginThrottle.failure_count,
                ),
            ),
        )


async def authenticate(
    session: AsyncSession,
    form: LoginForm,
    peer_host: str,
    now: datetime | None = None,
) -> User:
    """Authenticate generically and maintain a database-backed failure window."""
    attempted_at = now if now is not None else datetime.now(UTC)
    key_hash = throttle_key(form.username, peer_host)
    throttle = await session.get(LoginThrottle, key_hash)
    active_throttle = (
        throttle is not None
        and throttle.failure_count >= THROTTLE_LIMIT
        and attempted_at - _window_start(throttle.window_started_at) < THROTTLE_WINDOW
    )
    user = await session.scalar(
        select(User).where(func.lower(User.username) == form.username),
    )
    password_hash = user.password_hash if user is not None else DUMMY_HASH
    verified, updated_hash = PasswordHash.recommended().verify_and_update(
        form.password,
        password_hash,
    )
    if active_throttle or user is None or not user.is_active or not verified:
        if not active_throttle:
            await _register_failure(session, key_hash, attempted_at)
        raise LoginDeniedError(GENERIC_LOGIN_ERROR)
    if updated_hash is not None:
        user.password_hash = updated_hash
    _ = await session.execute(
        delete(LoginThrottle).where(LoginThrottle.key_hash == key_hash),
    )
    return user
