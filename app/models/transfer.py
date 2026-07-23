"""Immutable point-transfer ledger model."""

from datetime import datetime
from typing import NoReturn, override

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    column,
    event,
    func,
    literal,
)
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapped, Mapper, ORMExecuteState, Session, mapped_column
from sqlalchemy.sql.schema import SchemaItem

from app.models.base import Base
from app.types import TransferId, UserId


class ImmutableTransferError(TypeError):
    """Raised when application code attempts to mutate a ledger row."""

    @override
    def __str__(self) -> str:
        """Return a stable boundary-safe message."""
        return "transfer rows are immutable"


class Transfer(Base):
    """Append-only ledger row managed by SQLAlchemy's unit of work."""

    __tablename__: str = "transfer"
    __table_args__: tuple[SchemaItem, ...] = (
        CheckConstraint(column("amount", Integer) > 0, name="amount_positive"),
        CheckConstraint(
            column("sender_id") != column("recipient_id"),
            name="participants_differ",
        ),
    )

    id: Mapped[TransferId] = mapped_column(primary_key=True)
    sender_id: Mapped[UserId] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT"),
        index=True,
    )
    recipient_id: Mapped[UserId] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT"),
        index=True,
    )
    amount: Mapped[int] = mapped_column()
    memo: Mapped[str] = mapped_column(
        String(200),
        default="",
        server_default=literal(""),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


@event.listens_for(Transfer, "before_update")
def reject_transfer_update(
    _mapper: Mapper[Transfer],
    _connection: Connection,
    _target: Transfer,
) -> NoReturn:
    """Enforce append-only transfer behavior in the application."""
    raise ImmutableTransferError


@event.listens_for(Transfer, "before_delete")
def reject_transfer_delete(
    _mapper: Mapper[Transfer],
    _connection: Connection,
    _target: Transfer,
) -> NoReturn:
    """Enforce append-only transfer behavior for tracked deletes."""
    raise ImmutableTransferError


def reject_transfer_bulk_update(state: ORMExecuteState) -> None:
    """Reject ORM-enabled bulk mutation that bypasses mapper events."""
    if (
        state.is_update or state.is_delete
    ) and state.bind_mapper is Transfer.__mapper__:
        raise ImmutableTransferError


event.listen(Session, "do_orm_execute", reject_transfer_bulk_update)
