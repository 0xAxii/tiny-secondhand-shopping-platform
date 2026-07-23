import pytest
from httpx2 import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Transfer, User
from tests.ledger.conftest import csrf, signup_login


@pytest.mark.anyio
async def test_ledger_pages_require_authentication(
    ledger_client: AsyncClient,
) -> None:
    assert (await ledger_client.get("/ledger/new")).status_code == 401
    assert (await ledger_client.get("/ledger")).status_code == 401
    assert (await ledger_client.delete("/ledger")).status_code == 405


@pytest.mark.anyio
async def test_transfer_route_csrf_validation_and_participant_history(
    ledger_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await signup_login(ledger_client, "alice", "pw-Alice-2026!")
    async with session_factory() as session:
        session.add(User(username="bob", password_hash="$argon2id$bob"))
        await session.commit()

    page = await ledger_client.get("/ledger/new")
    assert page.status_code == 200
    assert "현금 가치 없음" in page.text
    assert (
        await ledger_client.post(
            "/ledger",
            data={"recipient_username": "bob", "amount": "1", "memo": "no csrf"},
        )
    ).status_code == 403

    token = await csrf(ledger_client, "/ledger/new")
    sent = await ledger_client.post(
        "/ledger",
        data={
            "recipient_username": "bob",
            "amount": "2500",
            "memo": "책값",
            "csrf_token": token,
        },
    )
    assert sent.status_code == 303
    history = await ledger_client.get("/ledger")
    assert history.status_code == 200
    assert "alice" in history.text
    assert "bob" in history.text
    assert "2,500" in history.text
    assert "현금 가치 없음" in history.text

    token = await csrf(ledger_client, "/ledger/new")
    insufficient = await ledger_client.post(
        "/ledger",
        data={
            "recipient_username": "bob",
            "amount": "7501",
            "memo": "잔액 초과",
            "csrf_token": token,
        },
    )
    assert insufficient.status_code == 400
    assert "7,500 포인트" in insufficient.text

    async with session_factory() as session:
        result = await session.execute(select(User.username, User.balance))
        rows = dict(result.tuples().all())
        assert rows == {"alice": 7_500, "bob": 12_500}
        assert await session.scalar(select(func.count()).select_from(Transfer)) == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    "amount",
    ["", "0", "-1", "1.0", "1e3", "999999999999999999999"],
)
async def test_malformed_nonpositive_float_and_huge_amounts_do_not_mutate(
    ledger_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    amount: str,
) -> None:
    await signup_login(ledger_client, "alice", "pw-Alice-2026!")
    async with session_factory() as session:
        session.add(User(username="bob", password_hash="$argon2id$bob"))
        await session.commit()
    token = await csrf(ledger_client, "/ledger/new")

    response = await ledger_client.post(
        "/ledger",
        data={
            "recipient_username": "bob",
            "amount": amount,
            "memo": "invalid",
            "csrf_token": token,
        },
    )

    assert response.status_code == 422
    async with session_factory() as session:
        assert await session.scalar(select(func.sum(User.balance))) == 20_000
        assert await session.scalar(select(func.count()).select_from(Transfer)) == 0


@pytest.mark.anyio
async def test_oversized_memo_does_not_mutate(
    ledger_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await signup_login(ledger_client, "alice", "pw-Alice-2026!")
    async with session_factory() as session:
        session.add(User(username="bob", password_hash="$argon2id$bob"))
        await session.commit()
    token = await csrf(ledger_client, "/ledger/new")

    response = await ledger_client.post(
        "/ledger",
        data={
            "recipient_username": "bob",
            "amount": "1",
            "memo": "x" * 201,
            "csrf_token": token,
        },
    )

    assert response.status_code == 422
    async with session_factory() as session:
        assert await session.scalar(select(func.sum(User.balance))) == 20_000
        assert await session.scalar(select(func.count()).select_from(Transfer)) == 0
