"""Typed moderation form boundaries."""

from typing import Annotated, ClassVar

from pydantic import BaseModel, ConfigDict, Field


class ReportReason(BaseModel):
    """One immutable, bounded report reason."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        frozen=True,
        strict=True,
        str_strip_whitespace=True,
    )

    reason: Annotated[str, Field(min_length=10, max_length=500)]
