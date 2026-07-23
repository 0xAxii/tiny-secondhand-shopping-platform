from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

import anyio
import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from app.auth.dependencies import active_user, bump_session_version, current_user
from app.db import make_engine, make_session_factory
from app.models import Base, User
from app.settings import Settings
from tests.conftest import UserFactory

if TYPE_CHECKING:
    from starlette.types import Scope


class SessionValues(TypedDict):
    user_id: int | str | bool
    session_version: int | str
    csrf_token: str


def _request(session: SessionValues) -> Request:
    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "https",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "root_path": "",
        "headers": [],
        "client": ("127.0.0.1", 1),
        "server": ("test", 443),
        "session": session,
    }
    return Request(scope)


@pytest.mark.anyio
async def test_current_user_rejects_missing_and_stale_sessions(
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    user = await user_factory.create()
    await db_session.commit()

    stale = _request(
        {"user_id": int(user.id), "session_version": 9, "csrf_token": "token"},
    )
    with pytest.raises(HTTPException) as caught:
        _ = await current_user(stale, db_session)
    assert caught.value.status_code == 401
    assert stale.session == {}

    valid = _request(
        {"user_id": int(user.id), "session_version": 0, "csrf_token": "token"},
    )
    assert await current_user(valid, db_session) is user


@pytest.mark.anyio
@pytest.mark.parametrize(
    "identity",
    [
        SessionValues(user_id="1", session_version=0, csrf_token="token"),
        SessionValues(user_id=True, session_version=0, csrf_token="token"),
        SessionValues(user_id=1, session_version="0", csrf_token="token"),
        SessionValues(user_id=1, session_version=-1, csrf_token="token"),
    ],
)
async def test_current_user_rejects_malformed_identifiers(
    db_session: AsyncSession,
    identity: SessionValues,
) -> None:
    request = _request(identity)
    with pytest.raises(HTTPException) as caught:
        _ = await current_user(request, db_session)
    assert caught.value.status_code == 401
    assert request.session == {}


@pytest.mark.anyio
async def test_active_user_rejects_inactive_user(
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    user = await user_factory.create(active=False)
    await db_session.commit()
    request = _request(
        {"user_id": int(user.id), "session_version": 0, "csrf_token": "token"},
    )

    with pytest.raises(HTTPException) as caught:
        _ = await active_user(request, db_session)
    assert caught.value.status_code == 403
    assert request.session == {}


async def _concurrent_bumps(database_path: Path) -> tuple[set[int], int]:
    settings = Settings.model_validate(
        {"database_url": f"sqlite+aiosqlite:///{database_path}"},
    )
    engine = make_engine(settings)
    factory = make_session_factory(engine)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with factory.begin() as session:
        user = User(username="alice", password_hash="$argon2id$hash")
        session.add(user)
        await session.flush()
        user_id = user.id

    send, receive = anyio.create_memory_object_stream[int](2)
    ready = anyio.Event()

    async def bump() -> None:
        await ready.wait()
        async with factory.begin() as session:
            version = await bump_session_version(session, user_id)
        await send.send(version)

    versions: set[int] = set()
    async with send, receive, anyio.create_task_group() as task_group:
        _ = task_group.start_soon(bump)
        _ = task_group.start_soon(bump)
        ready.set()
        versions = {await receive.receive(), await receive.receive()}
    async with factory() as session:
        final = await session.get(User, user_id)
        assert final is not None
        final_version = final.session_version
        stale = _request(
            {"user_id": int(user_id), "session_version": 1, "csrf_token": "token"},
        )
        with pytest.raises(HTTPException):
            _ = await current_user(stale, session)
        greatest = _request(
            {"user_id": int(user_id), "session_version": 2, "csrf_token": "token"},
        )
        assert await current_user(greatest, session) is final
    await engine.dispose()
    return versions, final_version


@pytest.mark.anyio
async def test_concurrent_version_bumps_are_distinct_and_greatest_is_valid(
    tmp_path: Path,
) -> None:
    versions, final_version = await _concurrent_bumps(tmp_path / "concurrent.db")

    assert versions == {1, 2}
    assert final_version == 2
