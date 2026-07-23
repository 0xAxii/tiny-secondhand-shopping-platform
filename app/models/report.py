"""User and product moderation report persistence model."""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    column,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.schema import SchemaItem

from app.models.base import Base
from app.types import ProductId, ReportId, UserId


class Report(Base):
    """Immutable moderation evidence row."""

    __tablename__: str = "report"
    __table_args__: tuple[SchemaItem, ...] = (
        CheckConstraint(
            column("user_id").is_not(None) != column("product_id").is_not(None),
            name="exactly_one_target",
        ),
        Index(
            "uq_report_reporter_user",
            "reporter_id",
            "user_id",
            unique=True,
            sqlite_where=column("user_id").is_not(None),
            postgresql_where=column("user_id").is_not(None),
        ),
        Index(
            "uq_report_reporter_product",
            "reporter_id",
            "product_id",
            unique=True,
            sqlite_where=column("product_id").is_not(None),
            postgresql_where=column("product_id").is_not(None),
        ),
    )

    id: Mapped[ReportId] = mapped_column(primary_key=True)
    reporter_id: Mapped[UserId] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT"),
        index=True,
    )
    user_id: Mapped[UserId | None] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT"),
    )
    product_id: Mapped[ProductId | None] = mapped_column(
        ForeignKey("product.id", ondelete="RESTRICT"),
    )
    reason: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
