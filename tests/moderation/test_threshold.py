import pytest
from httpx2 import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.moderation.schemas import ReportReason
from app.features.moderation.service import ReportAccepted, report_product, report_user
from app.models import Product, User
from tests.moderation.conftest import signup_login


@pytest.mark.anyio
async def test_third_product_report_blocks_once_and_fourth_preserves_timestamp(
    db_session: AsyncSession,
) -> None:
    # Given
    seller = User(username="seller", password_hash="$argon2id$seller")
    reporters = [
        User(username=f"reporter{number}", password_hash=f"$argon2id$r{number}")
        for number in range(2)
    ]
    db_session.add_all([seller, *reporters])
    await db_session.flush()
    product = Product(
        seller_id=seller.id,
        name="target",
        description="target",
        point_price=1,
        photo_key="target.jpg",
        report_count=2,
    )
    db_session.add(product)
    await db_session.commit()
    reason = ReportReason(reason="상품 설명과 실제 상태가 크게 다릅니다.")

    # When
    third = await report_product(db_session, reporters[0].id, product.id, reason)
    await db_session.commit()
    fourth = await report_product(db_session, reporters[1].id, product.id, reason)
    await db_session.commit()

    # Then
    assert isinstance(third, ReportAccepted)
    assert isinstance(fourth, ReportAccepted)
    await db_session.refresh(product)
    assert (third.count, fourth.count) == (3, 4)
    assert third.enforced is True
    assert product.is_blocked is True
    assert third.enforced_at is not None
    assert fourth.enforced_at == third.enforced_at == product.moderation_enforced_at


@pytest.mark.anyio
async def test_third_user_report_deactivates_existing_session_immediately(
    moderation_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    # Given
    await signup_login(moderation_client, "eve")
    eve = await db_session.scalar(select(User).where(User.username == "eve"))
    assert eve is not None
    reporters = [
        User(username=f"watcher{number}", password_hash=f"$argon2id$w{number}")
        for number in range(3)
    ]
    db_session.add_all(reporters)
    eve.report_count = 2
    await db_session.commit()

    # When
    result = await report_user(
        db_session,
        reporters[0].id,
        eve.id,
        ReportReason(reason="지속적으로 거래 약속을 지키지 않았습니다."),
    )
    await db_session.commit()
    protected = await moderation_client.get("/mypage")

    # Then
    assert isinstance(result, ReportAccepted)
    assert result.count == 3
    assert protected.status_code == 403
