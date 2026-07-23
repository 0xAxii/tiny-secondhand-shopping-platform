import pytest
from sqlalchemy import select
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.models import Product
from tests.conftest import UserFactory


@pytest.mark.anyio
async def test_eager_product_context_performs_no_lazy_query(
    db_session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    user_factory: UserFactory,
) -> None:
    seller = await user_factory.create()
    db_session.add(
        Product(
            seller_id=seller.id,
            name="lamp",
            description="desk lamp",
            point_price=50,
            photo_key="products/lamp.webp",
        ),
    )
    await db_session.commit()

    async with session_factory() as session:
        result = await session.execute(
            select(Product).options(selectinload(Product.seller)),
        )
        product = result.scalar_one()
    assert product.seller.username == "alice"


@pytest.mark.anyio
async def test_unloaded_relationship_rejects_implicit_lazy_query(
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    seller = await user_factory.create()
    db_session.add(
        Product(
            seller_id=seller.id,
            name="lamp",
            description="desk lamp",
            point_price=50,
            photo_key="products/lamp.webp",
        ),
    )
    await db_session.commit()
    result = await db_session.execute(select(Product))
    product = result.scalar_one()

    with pytest.raises(InvalidRequestError, match="lazy='raise'"):
        _ = product.seller
