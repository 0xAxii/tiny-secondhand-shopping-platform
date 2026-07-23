"""Marketplace user persistence model."""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    column,
    false,
    func,
    literal,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.schema import SchemaItem

from app.models.base import Base
from app.types import UserId


class User(Base):
    """Mutable account row managed by SQLAlchemy's unit of work."""

    __tablename__: str = "user"
    __table_args__: tuple[SchemaItem, ...] = (
        CheckConstraint(column("balance", Integer) >= 0, name="balance_nonnegative"),
        CheckConstraint(
            column("session_version", Integer) >= 0,
            name="session_version_nonnegative",
        ),
        CheckConstraint(
            column("report_count", Integer) >= 0,
            name="report_count_nonnegative",
        ),
        CheckConstraint(
            column("password_hash").like("$argon2%"),
            name="password_hash_argon2",
        ),
        UniqueConstraint("username", name="uq_user_username"),
        Index(
            "uq_user_username_normalized",
            func.lower(column("username")),
            unique=True,
        ),
    )

    id: Mapped[UserId] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50))
    password_hash: Mapped[str] = mapped_column(String(255))
    bio: Mapped[str] = mapped_column(
        Text,
        default="",
        server_default=literal(""),
    )
    balance: Mapped[int] = mapped_column(
        default=10_000,
        server_default=literal(10_000),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
    )
    is_staff: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=false(),
    )
    session_version: Mapped[int] = mapped_column(
        default=0,
        server_default=literal(0),
    )
    report_count: Mapped[int] = mapped_column(
        default=0,
        server_default=literal(0),
    )
    moderation_enforced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=None,
    )
