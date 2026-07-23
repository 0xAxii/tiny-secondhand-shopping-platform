from datetime import UTC, datetime

import pytest
from httpx2 import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import LoginThrottle, Message, Product, Report, StaffAudit, User
from tests.staff.conftest import create_user, login


@pytest.mark.anyio
async def test_allowed_mutations_each_write_exactly_one_audit(
    staff_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    staff = await create_user(session_factory, "operator", staff=True)
    target = await create_user(session_factory, "member")
    other = await create_user(session_factory, "other")
    async with session_factory() as session:
        product = Product(
            seller_id=target.id,
            name="테스트 상품",
            description="설명",
            point_price=10,
            photo_key="test.jpg",
        )
        message = Message(sender_id=target.id, recipient_id=None, content="삭제할 글")
        report = Report(
            reporter_id=other.id,
            user_id=target.id,
            product_id=None,
            reason="삭제할 신고 사유입니다",
        )
        throttle = LoginThrottle(
            key_hash="a" * 64,
            failure_count=3,
            window_started_at=datetime.now(UTC),
        )
        session.add_all((product, message, report, throttle))
        await session.commit()
    token = await login(staff_client, staff.username)
    actions = (
        (f"/staff/users/{target.id}/deactivate", None),
        (f"/staff/users/{target.id}/activate", None),
        (f"/staff/products/{product.id}/block", None),
        (f"/staff/products/{product.id}/unblock", None),
        (f"/staff/messages/{message.id}/delete", None),
        (f"/staff/reports/{report.id}/delete", None),
        ("/staff/login-throttles/reset", None),
        (f"/staff/products/{product.id}/delete", None),
    )
    for path, _ in actions:
        response = await staff_client.post(
            path,
            data={"csrf_token": token, "reason": "  운영 정책에 따른 조치  "},
        )
        assert response.status_code == 303
    async with session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(StaffAudit)) == 8
        rows = (await session.scalars(select(StaffAudit))).all()
        assert {row.actor_id for row in rows} == {staff.id}
        assert all(row.reason == "운영 정책에 따른 조치" for row in rows)


@pytest.mark.anyio
async def test_forbidden_actions_never_change_state_or_audit(
    staff_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    staff = await create_user(session_factory, "operator", staff=True)
    second_staff = await create_user(session_factory, "backup", staff=True)
    member = await create_user(session_factory, "member")
    token = await login(staff_client, staff.username)
    for path, data in (
        (
            f"/staff/users/{staff.id}/deactivate",
            {"csrf_token": token, "reason": "self"},
        ),
        (
            f"/staff/users/{second_staff.id}/deactivate",
            {"csrf_token": token, "reason": "staff"},
        ),
        (f"/staff/users/{member.id}/deactivate", {"reason": "missing csrf"}),
    ):
        assert (await staff_client.post(path, data=data)).status_code == 403
    assert (
        await staff_client.get(f"/staff/users/{member.id}/deactivate")
    ).status_code == 405
    assert (await staff_client.post("/staff/transfers/1/delete")).status_code == 404
    async with session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(StaffAudit)) == 0
        stored = await session.get(User, member.id)
        assert stored is not None
        assert stored.is_active


@pytest.mark.anyio
async def test_invalid_reason_has_persistent_associated_korean_error(
    staff_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    staff = await create_user(session_factory, "operator", staff=True)
    member = await create_user(session_factory, "member")
    token = await login(staff_client, staff.username)
    page = await staff_client.get("/staff/users")
    assert 'aria-describedby="reason-help-' in page.text
    assert "조치 사유를 3자 이상 입력해 주세요." in page.text

    response = await staff_client.post(
        f"/staff/users/{member.id}/deactivate",
        data={"csrf_token": token, "reason": ""},
    )
    assert response.status_code == 422
    assert 'aria-invalid="true"' in response.text
    assert 'aria-describedby="reason-error"' in response.text
    assert "조치 사유를 3자 이상 입력해 주세요." in response.text


@pytest.mark.anyio
async def test_whitespace_only_reason_does_not_mutate_or_audit(
    staff_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    staff = await create_user(session_factory, "operator", staff=True)
    member = await create_user(session_factory, "member")
    token = await login(staff_client, staff.username)

    response = await staff_client.post(
        f"/staff/users/{member.id}/deactivate",
        data={"csrf_token": token, "reason": " \t "},
    )

    assert response.status_code == 422
    async with session_factory() as session:
        stored = await session.get(User, member.id)
        assert stored is not None
        assert stored.is_active
        assert await session.scalar(select(func.count()).select_from(StaffAudit)) == 0
