"""Secondhand product persistence model."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    column,
    false,
    literal,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.schema import SchemaItem

from app.models.base import Base
from app.types import ProductId, UserId

if TYPE_CHECKING:
    from app.models.user import User


class Product(Base):
    """Mutable listing row managed by SQLAlchemy's unit of work."""

    __tablename__: str = "product"
    __table_args__: tuple[SchemaItem, ...] = (
        CheckConstraint(column("point_price", Integer) > 0, name="price_positive"),
        CheckConstraint(
            column("report_count", Integer) >= 0,
            name="report_count_nonnegative",
        ),
        CheckConstraint(
            (column("photo_key") != "")
            & ~column("photo_key").like("/%")
            & ~column("photo_key").like("%..%"),
            name="photo_key_relative",
        ),
    )

    id: Mapped[ProductId] = mapped_column(primary_key=True)
    seller_id: Mapped[UserId] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT"),
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)
    point_price: Mapped[int] = mapped_column()
    photo_key: Mapped[str] = mapped_column(String(255))
    is_blocked: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=false(),
    )
    report_count: Mapped[int] = mapped_column(
        default=0,
        server_default=literal(0),
    )
    moderation_enforced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=None,
    )
    seller: Mapped["User"] = relationship(lazy="raise")
