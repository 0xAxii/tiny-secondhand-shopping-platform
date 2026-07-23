import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.moderation.schemas import ReportReason
from app.features.moderation.service import (
    AlreadyReported,
    ReportAccepted,
    ReportFailure,
    ReportRejectedError,
    report_product,
    report_user,
)
from app.models import Product, Report, User


def test_reason_is_frozen_and_enforces_ten_to_five_hundred_characters() -> None:
    # Given / When / Then
    with pytest.raises(ValidationError):
        _ = ReportReason(reason="too short")
    with pytest.raises(ValidationError):
        _ = ReportReason(reason="가" * 501)
    command = ReportReason(reason="충분히 구체적인 신고 사유입니다.")
    with pytest.raises(ValidationError):
        command.reason = "변경할 수 없음"


@pytest.mark.anyio
async def test_duplicate_self_own_product_and_staff_reports_do_not_mutate(
    db_session: AsyncSession,
) -> None:
    # Given
    reporter = User(username="alice", password_hash="$argon2id$alice")
    target = User(username="bob", password_hash="$argon2id$bob")
    staff = User(username="staff", password_hash="$argon2id$staff", is_staff=True)
    db_session.add_all([reporter, target, staff])
    await db_session.flush()
    own_product = Product(
        seller_id=reporter.id,
        name="own",
        description="own",
        point_price=1,
        photo_key="own.jpg",
    )
    db_session.add(own_product)
    await db_session.commit()
    reporter_id = reporter.id
    target_id = target.id
    staff_id = staff.id
    own_product_id = own_product.id
    reason = ReportReason(reason="반복적으로 부적절한 행동을 했습니다.")

    # When / Then
    for operation, failure in (
        (
            lambda: report_user(db_session, reporter_id, reporter_id, reason),
            ReportFailure.SELF,
        ),
        (
            lambda: report_user(db_session, reporter_id, staff_id, reason),
            ReportFailure.STAFF,
        ),
        (
            lambda: report_product(db_session, reporter_id, own_product_id, reason),
            ReportFailure.OWN_PRODUCT,
        ),
    ):
        with pytest.raises(ReportRejectedError) as rejected:
            _ = await operation()
        assert rejected.value.failure is failure
        await db_session.rollback()

    first = await report_user(db_session, reporter_id, target_id, reason)
    await db_session.commit()
    duplicate = await report_user(db_session, reporter_id, target_id, reason)
    await db_session.commit()
    assert isinstance(first, ReportAccepted)
    assert isinstance(duplicate, AlreadyReported)
    assert first.count == 1
    assert duplicate.failure is ReportFailure.ALREADY_REPORTED
    stored_count = await db_session.scalar(
        select(User.report_count).where(User.id == target_id),
    )
    assert stored_count == 1
    assert await db_session.scalar(select(func.count()).select_from(Report)) == 1


@pytest.mark.anyio
async def test_inactive_reporter_is_rejected_without_mutation(
    db_session: AsyncSession,
) -> None:
    # Given
    reporter = User(
        username="inactive",
        password_hash="$argon2id$inactive",
        is_active=False,
    )
    target = User(username="target", password_hash="$argon2id$target")
    db_session.add_all([reporter, target])
    await db_session.commit()

    # When
    with pytest.raises(ReportRejectedError) as rejected:
        _ = await report_user(
            db_session,
            reporter.id,
            target.id,
            ReportReason(reason="비활성 계정에서 시도한 신고 사유입니다."),
        )

    # Then
    assert rejected.value.failure is ReportFailure.REPORTER_INACTIVE
    assert target.report_count == 0
