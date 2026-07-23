"""Atomic report insertion and threshold enforcement."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Final, Literal, override

from pydantic import TypeAdapter
from sqlalchemy import Update, case, false, func, select, true, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.moderation.schemas import ReportReason
from app.models import Product, Report, User
from app.types import ProductId, UserId

THRESHOLD: Final = 3
PRODUCT_TARGET_ADAPTER: Final[TypeAdapter[tuple[UserId, bool]]] = TypeAdapter(
    tuple[UserId, bool],
)
UPDATE_RESULT_ADAPTER: Final[TypeAdapter[tuple[int, bool, datetime | None]]] = (
    TypeAdapter(tuple[int, bool, datetime | None])
)


class ReportFailure(StrEnum):
    """Expected reasons a report cannot be accepted."""

    ALREADY_REPORTED = "already_reported"
    OWN_PRODUCT = "own_product"
    REPORTER_INACTIVE = "reporter_inactive"
    SELF = "self"
    STAFF = "staff"
    TARGET_UNAVAILABLE = "target_unavailable"


@dataclass(frozen=True, slots=True)
class ReportRejectedError(Exception):
    """Typed report rejection that aborts the request."""

    failure: ReportFailure

    @override
    def __str__(self) -> str:
        return self.failure.value


@dataclass(frozen=True, slots=True)
class ReportAccepted:
    """State returned by one successful target update."""

    count: int
    enforced: bool
    enforced_at: datetime | None


@dataclass(frozen=True, slots=True)
class AlreadyReported:
    """Duplicate result after a rolled-back insert savepoint."""

    failure: Literal[ReportFailure.ALREADY_REPORTED] = ReportFailure.ALREADY_REPORTED


ReportResult = ReportAccepted | AlreadyReported


def product_update_statement(product_id: ProductId) -> Update:
    """Build the single conditional product threshold update."""
    new_count = Product.report_count + 1
    crosses_threshold = (Product.report_count < THRESHOLD) & (new_count >= THRESHOLD)
    return (
        update(Product)
        .where(Product.id == product_id)
        .values(
            report_count=new_count,
            is_blocked=case(
                (new_count >= THRESHOLD, true()),
                else_=Product.is_blocked,
            ),
            moderation_enforced_at=case(
                (crosses_threshold, func.current_timestamp()),
                else_=Product.moderation_enforced_at,
            ),
        )
        .returning(
            Product.report_count,
            Product.is_blocked,
            Product.moderation_enforced_at,
        )
    )


def user_update_statement(user_id: UserId) -> Update:
    """Build the single conditional user threshold update."""
    new_count = User.report_count + 1
    crosses_threshold = (User.report_count < THRESHOLD) & (new_count >= THRESHOLD)
    return (
        update(User)
        .where(User.id == user_id)
        .values(
            report_count=new_count,
            is_active=case(
                (new_count >= THRESHOLD, false()),
                else_=User.is_active,
            ),
            moderation_enforced_at=case(
                (crosses_threshold, func.current_timestamp()),
                else_=User.moderation_enforced_at,
            ),
        )
        .returning(
            User.report_count,
            User.is_active,
            User.moderation_enforced_at,
        )
    )


def _is_target_duplicate(error: IntegrityError, target_column: str) -> bool:
    message = str(error.orig).lower()
    return (
        f"uq_report_reporter_{target_column}" in message
        or f"report.reporter_id, report.{target_column}_id" in message
    )


async def _active_reporter(session: AsyncSession, reporter_id: UserId) -> None:
    active = await session.scalar(
        select(User.is_active).where(User.id == reporter_id),
    )
    if active is not True:
        raise ReportRejectedError(ReportFailure.REPORTER_INACTIVE)


async def _insert(
    session: AsyncSession,
    report: Report,
    target_column: str,
) -> AlreadyReported | None:
    try:
        async with session.begin_nested():
            session.add(report)
            await session.flush()
    except IntegrityError as error:
        if _is_target_duplicate(error, target_column):
            return AlreadyReported()
        raise
    return None


async def report_product(
    session: AsyncSession,
    reporter_id: UserId,
    product_id: ProductId,
    command: ReportReason,
) -> ReportResult:
    """Validate, insert evidence, and atomically update one product."""
    await _active_reporter(session, reporter_id)
    target_row = (
        await session.execute(
            select(Product.seller_id, User.is_staff)
            .join(User, User.id == Product.seller_id)
            .where(Product.id == product_id),
        )
    ).one_or_none()
    if target_row is None:
        raise ReportRejectedError(ReportFailure.TARGET_UNAVAILABLE)
    seller_id, seller_is_staff = PRODUCT_TARGET_ADAPTER.validate_python(target_row)
    if seller_id == reporter_id:
        raise ReportRejectedError(ReportFailure.OWN_PRODUCT)
    if seller_is_staff:
        raise ReportRejectedError(ReportFailure.STAFF)
    duplicate = await _insert(
        session,
        Report(
            reporter_id=reporter_id,
            user_id=None,
            product_id=product_id,
            reason=command.reason,
        ),
        "product",
    )
    if duplicate is not None:
        return duplicate
    count, blocked, enforced_at = UPDATE_RESULT_ADAPTER.validate_python(
        (await session.execute(product_update_statement(product_id))).one(),
    )
    return ReportAccepted(count=count, enforced=blocked, enforced_at=enforced_at)


async def report_user(
    session: AsyncSession,
    reporter_id: UserId,
    user_id: UserId,
    command: ReportReason,
) -> ReportResult:
    """Validate, insert evidence, and atomically update one user."""
    await _active_reporter(session, reporter_id)
    target = await session.get(User, user_id)
    if target is None:
        raise ReportRejectedError(ReportFailure.TARGET_UNAVAILABLE)
    if target.id == reporter_id:
        raise ReportRejectedError(ReportFailure.SELF)
    if target.is_staff:
        raise ReportRejectedError(ReportFailure.STAFF)
    duplicate = await _insert(
        session,
        Report(
            reporter_id=reporter_id,
            user_id=user_id,
            product_id=None,
            reason=command.reason,
        ),
        "user",
    )
    if duplicate is not None:
        return duplicate
    count, active, enforced_at = UPDATE_RESULT_ADAPTER.validate_python(
        (await session.execute(user_update_statement(user_id))).one(),
    )
    return ReportAccepted(
        count=count,
        enforced=not active,
        enforced_at=enforced_at,
    )
