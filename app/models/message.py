"""Global and direct chat message persistence model."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, column, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.schema import SchemaItem

from app.models.base import Base
from app.types import MessageId, UserId


class Message(Base):
    """Mutable chat row managed by SQLAlchemy's unit of work."""

    __tablename__: str = "message"
    __table_args__: tuple[SchemaItem, ...] = (
        CheckConstraint(
            column("recipient_id").is_(None)
            | (column("recipient_id") != column("sender_id")),
            name="recipient_differs_from_sender",
        ),
    )

    id: Mapped[MessageId] = mapped_column(primary_key=True)
    sender_id: Mapped[UserId] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT"),
        index=True,
    )
    recipient_id: Mapped[UserId | None] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT"),
        index=True,
    )
    content: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
