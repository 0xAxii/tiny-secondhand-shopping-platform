"""Hashed login-attempt throttle persistence model."""

from datetime import datetime
from typing import Final

from sqlalchemy import CheckConstraint, DateTime, Integer, String, column, func, literal
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.schema import SchemaItem

from app.models.base import Base

SHA256_HEX_LENGTH: Final = 64


class LoginThrottle(Base):
    """Mutable failed-login window managed by SQLAlchemy."""

    __tablename__: str = "login_throttle"
    __table_args__: tuple[SchemaItem, ...] = (
        CheckConstraint(
            column("failure_count", Integer) >= 0,
            name="failure_count_nonnegative",
        ),
        CheckConstraint(
            func.length(column("key_hash")) == SHA256_HEX_LENGTH,
            name="key_hash_sha256_length",
        ),
    )

    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    failure_count: Mapped[int] = mapped_column(
        default=0,
        server_default=literal(0),
    )
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
