from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.chat.service import direct_messages, global_messages
from app.models import Message
from tests.conftest import UserFactory


@pytest.mark.anyio
async def test_global_messages_are_newest_fifty_in_chronological_order(
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    sender = await user_factory.create()
    start = datetime(2026, 1, 1, tzinfo=UTC)
    db_session.add_all(
        [
            Message(
                sender_id=sender.id,
                content=f"message-{index}",
                created_at=start + timedelta(seconds=index),
            )
            for index in range(55)
        ],
    )
    await db_session.commit()
    messages = await global_messages(db_session)
    assert len(messages) == 50
    assert messages[0].content == "message-5"
    assert messages[-1].content == "message-54"


@pytest.mark.anyio
async def test_direct_messages_only_include_both_participant_directions(
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    alice = await user_factory.create()
    bob = await user_factory.create("bob")
    charlie = await user_factory.create("charlie")
    db_session.add_all(
        [
            Message(sender_id=alice.id, recipient_id=bob.id, content="ab"),
            Message(sender_id=bob.id, recipient_id=alice.id, content="ba"),
            Message(sender_id=charlie.id, recipient_id=alice.id, content="ca"),
        ],
    )
    await db_session.commit()
    messages = await direct_messages(db_session, alice.id, bob.id)
    assert [message.content for message in messages] == ["ab", "ba"]
