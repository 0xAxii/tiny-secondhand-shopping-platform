import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.ledger.schemas import TransferCommand
from app.features.ledger.service import (
    TransferFailure,
    TransferRejectedError,
    credit_statement,
    debit_statement,
    history_for,
    insert_statement,
    transfer_points,
)
from app.models import Transfer, User
from app.types import UserId
from tests.conftest import UserFactory


async def balances(session: AsyncSession) -> dict[str, int]:
    rows = await session.execute(select(User.username, User.balance))
    return dict(rows.tuples().all())


@pytest.mark.anyio
async def test_success_conserves_points_and_limits_history_to_participants(
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    alice = await user_factory.create("alice")
    bob = await user_factory.create("bob")
    charlie = await user_factory.create("charlie")
    await db_session.commit()

    await transfer_points(
        db_session,
        alice.id,
        TransferCommand(recipient_username="bob", amount=2_500, memo="책값"),
    )
    await db_session.commit()

    assert await balances(db_session) == {
        "alice": 7_500,
        "bob": 12_500,
        "charlie": 10_000,
    }
    assert await db_session.scalar(select(func.count()).select_from(Transfer)) == 1
    alice_history = await history_for(db_session, alice.id)
    bob_history = await history_for(db_session, bob.id)
    assert alice_history == bob_history
    assert len(alice_history) == 1
    assert alice_history[0].sender_username == "alice"
    assert alice_history[0].recipient_username == "bob"
    assert alice_history[0].amount == 2_500
    assert await history_for(db_session, charlie.id) == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("recipient", "amount", "failure"),
    [
        ("alice", 1, TransferFailure.SELF_TRANSFER),
        ("inactive", 1, TransferFailure.RECIPIENT_UNAVAILABLE),
        ("nobody", 1, TransferFailure.RECIPIENT_UNAVAILABLE),
        ("bob", 10_001, TransferFailure.INSUFFICIENT_BALANCE),
    ],
)
async def test_rejections_roll_back_every_change(
    db_session: AsyncSession,
    user_factory: UserFactory,
    recipient: str,
    amount: int,
    failure: TransferFailure,
) -> None:
    alice = await user_factory.create("alice")
    _ = await user_factory.create("bob")
    _ = await user_factory.create("inactive", active=False)
    await db_session.commit()
    before = await balances(db_session)

    with pytest.raises(TransferRejectedError) as caught:
        await transfer_points(
            db_session,
            alice.id,
            TransferCommand(
                recipient_username=recipient,
                amount=amount,
                memo="실패",
            ),
        )
    await db_session.rollback()

    assert caught.value.failure is failure
    assert await balances(db_session) == before
    assert await db_session.scalar(select(func.count()).select_from(Transfer)) == 0


@pytest.mark.anyio
async def test_tracked_and_bulk_transfer_mutation_are_rejected(
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    alice = await user_factory.create("alice")
    _ = await user_factory.create("bob")
    await db_session.commit()
    await transfer_points(
        db_session,
        alice.id,
        TransferCommand(recipient_username="bob", amount=1, memo="원본"),
    )
    await db_session.commit()
    transfer = await db_session.scalar(select(Transfer))
    assert transfer is not None

    transfer.memo = "수정"
    with pytest.raises(TypeError, match="immutable"):
        await db_session.commit()
    await db_session.rollback()
    with pytest.raises(TypeError, match="immutable"):
        _ = await db_session.execute(update(Transfer).values(memo="일괄 수정"))


@pytest.mark.anyio
async def test_tracked_transfer_delete_is_rejected_and_session_recovers(
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    alice = await user_factory.create("alice")
    _ = await user_factory.create("bob")
    await db_session.commit()
    await transfer_points(
        db_session,
        alice.id,
        TransferCommand(recipient_username="bob", amount=1, memo="원본"),
    )
    await db_session.commit()
    transfer = await db_session.scalar(select(Transfer))
    assert transfer is not None

    await db_session.delete(transfer)
    with pytest.raises(TypeError, match="immutable"):
        await db_session.commit()
    await db_session.rollback()

    assert await db_session.scalar(select(func.count()).select_from(Transfer)) == 1
    assert await db_session.scalar(select(func.sum(User.balance))) == 20_000


@pytest.mark.anyio
async def test_bulk_transfer_delete_is_rejected_and_session_recovers(
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    alice = await user_factory.create("alice")
    _ = await user_factory.create("bob")
    await db_session.commit()
    await transfer_points(
        db_session,
        alice.id,
        TransferCommand(recipient_username="bob", amount=1, memo="원본"),
    )
    await db_session.commit()

    with pytest.raises(TypeError, match="immutable"):
        _ = await db_session.execute(delete(Transfer))
    await db_session.rollback()

    assert await db_session.scalar(select(func.count()).select_from(Transfer)) == 1
    assert await db_session.scalar(select(func.sum(User.balance))) == 20_000


def test_transfer_sequence_compiles_for_postgresql() -> None:
    dialect = postgresql.dialect()
    statements = (
        debit_statement(UserId(1), 25),
        credit_statement(UserId(2), 25),
        insert_statement(UserId(1), UserId(2), 25, "memo"),
    )
    compiled = [str(statement.compile(dialect=dialect)) for statement in statements]
    assert compiled[0].startswith('UPDATE "user" SET balance=')
    assert "balance >=" in compiled[0]
    assert compiled[1].startswith('UPDATE "user" SET balance=')
    assert compiled[2].startswith("INSERT INTO transfer")
