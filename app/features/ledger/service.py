"""Atomic point-transfer operations and participant-only history."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Final, override

from pydantic import TypeAdapter
from sqlalchemy import Insert, Update, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.features.ledger.schemas import TransferCommand
from app.models import Transfer, User
from app.types import TransferId, UserId

OPTIONAL_USER_ID: Final[TypeAdapter[UserId | None]] = TypeAdapter(UserId | None)


class TransferFailure(StrEnum):
    """Expected reasons a transfer cannot be completed."""

    SELF_TRANSFER = "self_transfer"
    RECIPIENT_UNAVAILABLE = "recipient_unavailable"
    INSUFFICIENT_BALANCE = "insufficient_balance"


@dataclass(frozen=True, slots=True)
class TransferRejectedError(Exception):
    """Typed expected transfer rejection."""

    failure: TransferFailure

    @override
    def __str__(self) -> str:
        return self.failure.value


@dataclass(frozen=True, slots=True)
class HistoryItem:
    """One participant-visible immutable transfer."""

    id: TransferId
    sender_username: str
    recipient_username: str
    amount: int
    memo: str
    created_at: datetime


def debit_statement(sender_id: UserId, amount: int) -> Update:
    """Build the portable conditional sender debit."""
    return (
        update(User)
        .where(User.id == sender_id, User.balance >= amount)
        .values(balance=User.balance - amount)
        .returning(User.id)
    )


def credit_statement(recipient_id: UserId, amount: int) -> Update:
    """Build the active-recipient credit."""
    return (
        update(User)
        .where(User.id == recipient_id, User.is_active.is_(True))
        .values(balance=User.balance + amount)
        .returning(User.id)
    )


def insert_statement(
    sender_id: UserId,
    recipient_id: UserId,
    amount: int,
    memo: str,
) -> Insert:
    """Build the append-only ledger insertion."""
    return insert(Transfer).values(
        sender_id=sender_id,
        recipient_id=recipient_id,
        amount=amount,
        memo=memo,
    )


async def transfer_points(
    session: AsyncSession,
    sender_id: UserId,
    command: TransferCommand,
) -> None:
    """Debit, credit, and append one ledger row as a single atomic unit."""
    recipient = await session.scalar(
        select(User).where(
            func.lower(User.username) == command.recipient_username,
        ),
    )
    if recipient is None or not recipient.is_active:
        raise TransferRejectedError(TransferFailure.RECIPIENT_UNAVAILABLE)
    if recipient.id == sender_id:
        raise TransferRejectedError(TransferFailure.SELF_TRANSFER)

    async with session.begin_nested():
        debited_id = OPTIONAL_USER_ID.validate_python(
            await session.scalar(debit_statement(sender_id, command.amount)),
        )
        if debited_id is None:
            raise TransferRejectedError(TransferFailure.INSUFFICIENT_BALANCE)
        credited_id = OPTIONAL_USER_ID.validate_python(
            await session.scalar(credit_statement(recipient.id, command.amount)),
        )
        if credited_id is None:
            raise TransferRejectedError(TransferFailure.RECIPIENT_UNAVAILABLE)
        _ = await session.execute(
            insert_statement(
                sender_id,
                recipient.id,
                command.amount,
                command.memo,
            ),
        )


async def history_for(
    session: AsyncSession,
    user_id: UserId,
) -> list[HistoryItem]:
    """Return only transfers where the current user is a participant."""
    sender = aliased(User)
    recipient = aliased(User)
    rows = await session.execute(
        select(
            Transfer.id,
            sender.username,
            recipient.username,
            Transfer.amount,
            Transfer.memo,
            Transfer.created_at,
        )
        .join(sender, Transfer.sender_id == sender.id)
        .join(recipient, Transfer.recipient_id == recipient.id)
        .where(
            or_(
                Transfer.sender_id == user_id,
                Transfer.recipient_id == user_id,
            ),
        )
        .order_by(Transfer.created_at.desc(), Transfer.id.desc()),
    )
    return [
        HistoryItem(
            id=transfer_id,
            sender_username=sender_username,
            recipient_username=recipient_username,
            amount=amount,
            memo=memo,
            created_at=created_at,
        )
        for (
            transfer_id,
            sender_username,
            recipient_username,
            amount,
            memo,
            created_at,
        ) in rows.tuples()
    ]
