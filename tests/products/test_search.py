import pytest
from httpx2 import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product
from tests.conftest import UserFactory


@pytest.mark.anyio
async def test_search_is_case_insensitive_literal_and_bounded(
    product_client: AsyncClient,
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    seller = await user_factory.create()
    db_session.add_all(
        (
            Product(
                seller_id=seller.id,
                name="KeyBoard 100%_REAL",
                description="secret",
                point_price=1,
                photo_key="one.png",
            ),
            Product(
                seller_id=seller.id,
                name="unrelated",
                description="secret",
                point_price=1,
                photo_key="two.png",
            ),
        ),
    )
    await db_session.commit()

    matched = await product_client.get("/products/", params={"q": "keyboard 100%_"})
    injected = await product_client.get("/products/", params={"q": "%' OR 1=1 --"})
    too_long = await product_client.get("/products/", params={"q": "x" * 101})
    bad_page = await product_client.get("/products/", params={"page": 0})
    assert "KeyBoard 100%_REAL" in matched.text
    assert "unrelated" not in matched.text
    assert "KeyBoard" not in injected.text
    assert too_long.status_code == bad_page.status_code == 422
