"""Atomic, audited staff mutations."""

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from fastapi import HTTPException, status
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.products.storage import ProductStorage
from app.features.staff.schemas import StaffMutation
from app.models import (
    LoginThrottle,
    Message,
    Product,
    Report,
    StaffAudit,
    User,
)
from app.settings import Settings
from app.types import MessageId, ProductId, ReportId, UserId

LOGGER: Final = logging.getLogger(__name__)


class StaffAction(StrEnum):
    """Audited staff operations."""

    ACTIVATE = "user.activate"
    BLOCK = "product.block"
    DEACTIVATE = "user.deactivate"
    DELETE_MESSAGE = "message.delete"
    DELETE_PRODUCT = "product.delete"
    DELETE_REPORT = "report.delete"
    RESET_THROTTLES = "login_throttle.reset_all"
    UNBLOCK = "product.unblock"


@dataclass(frozen=True, slots=True)
class AuditDetails:
    """Values that identify one staff mutation."""

    action: StaffAction
    target_type: str
    target_id: str
    reason: str


def add_audit(
    session: AsyncSession,
    actor: User,
    details: AuditDetails,
) -> None:
    """Stage exactly one audit row in the mutation transaction."""
    session.add(
        StaffAudit(
            actor_id=actor.id,
            action=details.action.value,
            target_type=details.target_type,
            target_id=details.target_id,
            reason=details.reason,
        ),
    )


async def set_user_active(
    session: AsyncSession,
    actor: User,
    target_id: UserId,
    *,
    active: bool,
    command: StaffMutation,
) -> None:
    """Activate or deactivate one nonstaff account."""
    target = await session.get(User, target_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    if target.id == actor.id or target.is_staff:
        raise HTTPException(status.HTTP_403_FORBIDDEN)
    target.is_active = active
    target.session_version += 1
    action = StaffAction.ACTIVATE if active else StaffAction.DEACTIVATE
    add_audit(
        session,
        actor,
        AuditDetails(action, "user", str(target.id), command.reason),
    )
    await session.commit()


async def set_product_blocked(
    session: AsyncSession,
    actor: User,
    target_id: ProductId,
    *,
    blocked: bool,
    command: StaffMutation,
) -> None:
    """Block or unblock one product."""
    target = await session.get(Product, target_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    target.is_blocked = blocked
    action = StaffAction.BLOCK if blocked else StaffAction.UNBLOCK
    add_audit(
        session,
        actor,
        AuditDetails(action, "product", str(target.id), command.reason),
    )
    await session.commit()


async def delete_product(
    session: AsyncSession,
    actor: User,
    target_id: ProductId,
    command: StaffMutation,
) -> None:
    """Delete one product atomically with its audit record."""
    target = await session.get(Product, target_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    photo_key = target.photo_key
    await session.delete(target)
    add_audit(
        session,
        actor,
        AuditDetails(
            StaffAction.DELETE_PRODUCT,
            "product",
            str(target.id),
            command.reason,
        ),
    )
    await session.commit()
    try:
        ProductStorage(Settings().media_directory).unlink(photo_key)
    except OSError:
        LOGGER.warning(
            "product.file_orphaned",
            extra={"product_id": target_id, "photo_key": photo_key},
        )


async def delete_message(
    session: AsyncSession,
    actor: User,
    target_id: MessageId,
    command: StaffMutation,
) -> None:
    """Delete one message atomically with its audit record."""
    target = await session.get(Message, target_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    await session.delete(target)
    add_audit(
        session,
        actor,
        AuditDetails(
            StaffAction.DELETE_MESSAGE,
            "message",
            str(target.id),
            command.reason,
        ),
    )
    await session.commit()


async def delete_report(
    session: AsyncSession,
    actor: User,
    target_id: ReportId,
    command: StaffMutation,
) -> None:
    """Delete one report atomically with its audit record."""
    target = await session.get(Report, target_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    await session.delete(target)
    add_audit(
        session,
        actor,
        AuditDetails(
            StaffAction.DELETE_REPORT,
            "report",
            str(target.id),
            command.reason,
        ),
    )
    await session.commit()


async def reset_login_throttles(
    session: AsyncSession,
    actor: User,
    command: StaffMutation,
) -> None:
    """Reset all opaque throttle records without exposing their hashes."""
    _ = await session.execute(delete(LoginThrottle))
    add_audit(
        session,
        actor,
        AuditDetails(
            StaffAction.RESET_THROTTLES,
            "login_throttle",
            "all",
            command.reason,
        ),
    )
    await session.commit()
