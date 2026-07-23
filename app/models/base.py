"""Declarative base and UTC timestamp helpers."""

from collections.abc import Callable
from datetime import UTC, datetime
from types import MappingProxyType
from typing import ClassVar

from sqlalchemy import Integer, MetaData
from sqlalchemy.orm import DeclarativeBase

from app.types import MessageId, ProductId, ReportId, TransferId, UserId

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def utc_now() -> datetime:
    """Return an aware UTC timestamp."""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Metadata root for mutable SQLAlchemy ORM entities."""

    metadata: ClassVar[MetaData] = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map: ClassVar[MappingProxyType[Callable[[int], int], Integer]] = (
        MappingProxyType(
            {
                UserId: Integer(),
                ProductId: Integer(),
                MessageId: Integer(),
                TransferId: Integer(),
                ReportId: Integer(),
            },
        )
    )
