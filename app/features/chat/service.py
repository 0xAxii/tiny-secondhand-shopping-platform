"""Persistence and authorization helpers for chat messages."""

from dataclasses import dataclass
from datetime import datetime
from typing import Final

from fastapi import HTTPException, status
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models import Message, User
from app.types import UserId

MAX_MESSAGES: Final = 50


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """Detached sender and message values safe for template rendering."""

    sender: str
    content: str
    created_at: datetime


async def find_recipient(session: AsyncSession, username: str) -> User:
    """Find an active direct-message recipient or return a generic 404."""
    user = await session.scalar(
        select(User).where(User.username == username, User.is_active.is_(True)),
    )
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return user


async def send_message(
    session: AsyncSession,
    sender: User,
    content: str,
    recipient: User | None = None,
) -> Message:
    """Persist one global or direct message after participant checks."""
    if recipient is not None and recipient.id == sender.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot message yourself",
        )
    message = Message(
        sender_id=sender.id,
        recipient_id=None if recipient is None else recipient.id,
        content=content,
    )
    session.add(message)
    await session.commit()
    return message


async def _messages(
    session: AsyncSession,
    predicate: ColumnElement[bool],
) -> list[ChatMessage]:
    query = (
        select(Message, User.username)
        .join(User, User.id == Message.sender_id)
        .where(predicate)
        .order_by(desc(Message.created_at), desc(Message.id))
        .limit(MAX_MESSAGES)
    )
    rows = list((await session.execute(query)).tuples())
    return [
        ChatMessage(
            sender=username, content=message.content, created_at=message.created_at
        )
        for message, username in reversed(rows)
    ]


async def global_messages(session: AsyncSession) -> list[ChatMessage]:
    """Return the newest global messages in chronological display order."""
    return await _messages(session, Message.recipient_id.is_(None))


async def direct_messages(
    session: AsyncSession,
    first: UserId,
    second: UserId,
) -> list[ChatMessage]:
    """Return only messages exchanged by the two supplied participants."""
    predicate = or_(
        and_(Message.sender_id == first, Message.recipient_id == second),
        and_(Message.sender_id == second, Message.recipient_id == first),
    )
    return await _messages(session, predicate)
