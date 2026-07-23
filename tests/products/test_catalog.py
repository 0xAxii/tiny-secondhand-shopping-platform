import pytest
from httpx2 import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product
from tests.conftest import UserFactory
from tests.products.conftest import create_product, png_bytes, signup_and_login


@pytest.mark.anyio
async def test_public_catalog_is_name_only_paginated_and_detail_is_complete(
    product_client: AsyncClient,
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    seller = await user_factory.create()
    db_session.add_all(
        Product(
            seller_id=seller.id,
            name=f"상품 {number:02}",
            description=f"비공개 설명 {number}",
            point_price=number + 1,
            photo_key=f"{number}.png",
        )
        for number in range(21)
    )
    await db_session.commit()

    first = await product_client.get("/products/")
    second = await product_client.get("/products/?page=2")
    assert first.status_code == second.status_code == 200
    assert first.text.count('class="product-link"') == 20
    assert "상품 20" in first.text
    assert "상품 00" in second.text
    assert "비공개 설명" not in first.text
    assert "포인트" not in first.text
    assert "<img" not in first.text

    detail = await product_client.get("/products/1")
    image = await product_client.get("/product-images/1")
    assert detail.status_code == 200
    assert "비공개 설명 0" in detail.text
    assert "alice" in detail.text
    assert image.status_code == 404


@pytest.mark.anyio
async def test_create_mine_and_blocked_exclusion(
    product_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await signup_and_login(product_client, "alice")
    product_id = await create_product(product_client)
    product = await db_session.scalar(select(Product).where(Product.id == product_id))
    assert product is not None
    assert product.seller_id > 0
    assert (await product_client.get("/products/mine")).status_code == 200

    product.is_blocked = True
    await db_session.commit()
    assert (await product_client.get(f"/products/{product_id}")).status_code == 404
    image = await product_client.get(f"/product-images/{product_id}")
    assert image.status_code == 404
    assert "기계식 키보드" not in (await product_client.get("/products/")).text


@pytest.mark.anyio
async def test_product_detail_declares_exact_uploaded_photo_dimensions(
    product_client: AsyncClient,
) -> None:
    await signup_and_login(product_client, "dimensions")
    product_id = await create_product(
        product_client,
        photo=png_bytes(width=3, height=2),
    )

    detail = await product_client.get(f"/products/{product_id}")

    assert detail.status_code == 200
    assert 'width="3" height="2"' in detail.text
