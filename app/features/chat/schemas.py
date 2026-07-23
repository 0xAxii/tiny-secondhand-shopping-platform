"""Validated chat request boundaries."""

from typing import Annotated, ClassVar

from pydantic import BaseModel, ConfigDict, Field

MessageContent = Annotated[str, Field(min_length=1, max_length=500)]
Username = Annotated[str, Field(min_length=3, max_length=30, pattern=r"^[a-z0-9_]+$")]


class ChatForm(BaseModel):
    """A bounded message body from a browser form."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        frozen=True, strict=True, extra="forbid"
    )

    content: MessageContent


class ChatPath(BaseModel):
    """A validated direct-chat username path segment."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        frozen=True, strict=True, extra="forbid"
    )

    username: Username
