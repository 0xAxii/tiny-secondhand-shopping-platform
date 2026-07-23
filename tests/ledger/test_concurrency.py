import anyio
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.features.ledger.schemas import TransferCommand
from app.features.ledger.service import TransferRejectedError, transfer_points
from app.models import Transfer, User


@pytest.mark.anyio
async def test_two_concurrent_debits_never_overdraw(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as setup:
        setup.add_all(
            [
                User(
                    username="alice",
                    password_hash="$argon2id$alice",
                    balance=100,
                ),
                User(username="bob", password_hash="$argon2id$bob"),
                User(username="charlie", password_hash="$argon2id$charlie"),
            ],
        )
        await setup.commit()
        alice_id = await setup.scalar(select(User.id).where(User.username == "alice"))
        assert alice_id is not None

    outcomes: list[bool] = []

    async def send(recipient: str) -> None:
        async with session_factory() as session:
            try:
                await transfer_points(
                    session,
                    alice_id,
                    TransferCommand(
                        recipient_username=recipient,
                        amount=80,
                        memo="동시",
                    ),
                )
                await session.commit()
            except TransferRejectedError:
                await session.rollback()
                outcomes.append(False)
            else:
                outcomes.append(True)

    async with anyio.create_task_group() as tasks:
        _ = tasks.start_soon(send, "bob")
        _ = tasks.start_soon(send, "charlie")

    async with session_factory() as verify:
        alice_balance = await verify.scalar(
            select(User.balance).where(User.username == "alice"),
        )
        total = await verify.scalar(select(func.sum(User.balance)))
        count = await verify.scalar(select(func.count()).select_from(Transfer))
    assert sorted(outcomes) == [False, True]
    assert alice_balance == 20
    assert total == 20_100
    assert count == 1
