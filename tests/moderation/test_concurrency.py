from __future__ import annotations

from typing import TYPE_CHECKING

import anyio
import pytest
from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql

from app.features.moderation.schemas import ReportReason
from app.features.moderation.service import (
    ReportAccepted,
    product_update_statement,
    report_product,
)
from app.models import Product, Report, User
from app.types import ProductId, UserId

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


@pytest.mark.anyio
@pytest.mark.parametrize("_repeat", range(5))
async def test_two_concurrent_reports_from_two_return_three_and_four(
    session_factory: async_sessionmaker[AsyncSession],
    _repeat: int,
) -> None:
    # Given
    async with session_factory() as setup:
        seller = User(username=f"seller{_repeat}", password_hash="$argon2id$s")
        reporters = [
            User(username=f"r{_repeat}-{number}", password_hash="$argon2id$r")
            for number in range(2)
        ]
        setup.add_all([seller, *reporters])
        await setup.flush()
        product = Product(
            seller_id=seller.id,
            name="target",
            description="target",
            point_price=1,
            photo_key=f"target{_repeat}.jpg",
            report_count=2,
        )
        setup.add(product)
        await setup.commit()
        product_id = product.id
        reporter_ids = tuple(reporter.id for reporter in reporters)
    ready = anyio.Event()
    lock = anyio.Lock()
    waiting = 0
    outcomes: list[tuple[int, datetime | None]] = []

    async def submit(reporter_id: UserId) -> None:
        nonlocal waiting
        async with lock:
            waiting += 1
            if waiting == 2:
                ready.set()
        await ready.wait()
        async with session_factory() as session:
            result = await report_product(
                session,
                reporter_id,
                product_id,
                ReportReason(reason="동시에 접수하는 충분한 신고 사유입니다."),
            )
            assert isinstance(result, ReportAccepted)
            await session.commit()
            outcomes.append((result.count, result.enforced_at))

    # When
    async with anyio.create_task_group() as tasks:
        for reporter_id in reporter_ids:
            _ = tasks.start_soon(submit, reporter_id)

    # Then
    async with session_factory() as verify:
        product = await verify.get(Product, product_id)
        rows = await verify.scalar(
            select(func.count())
            .select_from(Report)
            .where(Report.product_id == product_id),
        )
    assert product is not None
    assert {count for count, _timestamp in outcomes} == {3, 4}
    assert product.report_count == 4
    assert product.is_blocked is True
    assert rows == 2
    assert product.moderation_enforced_at is not None
    assert {timestamp for _count, timestamp in outcomes} == {
        product.moderation_enforced_at,
    }


def test_conditional_product_update_compiles_for_postgresql() -> None:
    # Given / When
    compiled = str(
        product_update_statement(ProductId(1)).compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        ),
    )

    # Then
    assert "UPDATE product" in compiled
    assert "RETURNING" in compiled
    assert "FOR UPDATE" not in compiled
