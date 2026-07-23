from datetime import UTC, datetime

import pytest
from httpx2 import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import LoginThrottle, StaffAudit, User
from tests.staff.conftest import create_user, login


@pytest.mark.anyio
async def test_staff_pages_require_active_staff_and_never_render_secrets(
    staff_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    assert (await staff_client.get("/staff/users")).status_code == 401
    _ = await create_user(session_factory, "member")
    _ = await login(staff_client, "member", staff_page=False)
    assert (await staff_client.get("/staff/users")).status_code == 403

    staff_client.cookies.clear()
    inactive = await create_user(session_factory, "inactive_staff", staff=True)
    _ = await login(staff_client, "inactive_staff")
    async with session_factory() as session:
        stored = await session.get(type(inactive), inactive.id)
        assert stored is not None
        stored.is_active = False
        await session.commit()
    assert (await staff_client.get("/staff/users")).status_code == 403

    staff_client.cookies.clear()
    _ = await create_user(session_factory, "operator", staff=True)
    async with session_factory() as session:
        session.add(
            LoginThrottle(
                key_hash="c" * 64,
                failure_count=2,
                window_started_at=datetime.now(UTC),
            ),
        )
        await session.commit()
    _ = await login(staff_client, "operator")
    for path in (
        "/staff/users",
        "/staff/products",
        "/staff/messages",
        "/staff/reports",
        "/staff/transfers",
        "/staff/login-throttles",
        "/staff/audits",
    ):
        response = await staff_client.get(path)
        assert response.status_code == 200
        assert "password_hash" not in response.text
        assert "$argon2" not in response.text
        assert "tiny_session" not in response.text
        assert "c" * 64 not in response.text


@pytest.mark.anyio
async def test_staff_lists_are_searchable_and_paginated(
    staff_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _ = await create_user(session_factory, "operator", staff=True)
    for number in range(22):
        _ = await create_user(session_factory, f"member{number:02}")
    _ = await login(staff_client, "operator")
    response = await staff_client.get("/staff/users?q=member21&page=1")
    assert response.status_code == 200
    assert "member21" in response.text
    assert "member20" not in response.text
    response = await staff_client.get("/staff/users?page=2")
    assert response.status_code == 200
    assert "page=1" in response.text


@pytest.mark.anyio
async def test_last_staff_cannot_deactivate_self(
    staff_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    staff = await create_user(session_factory, "only_staff", staff=True)
    token = await login(staff_client, staff.username)
    response = await staff_client.post(
        f"/staff/users/{staff.id}/deactivate",
        data={"csrf_token": token, "reason": "마지막 스태프 보호"},
    )
    assert response.status_code == 403
    async with session_factory() as session:
        stored = await session.get(User, staff.id)
        assert stored is not None
        assert stored.is_active
        assert await session.scalar(select(func.count()).select_from(StaffAudit)) == 0
