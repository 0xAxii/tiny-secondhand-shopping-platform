from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product
from tests.products.conftest import (
    create_product,
    csrf,
    png_bytes,
    signup_and_login,
)


def media_files(root: Path) -> list[Path]:
    return [path for path in root.rglob("*") if path.is_file()]


def browser_empty_file_multipart(fields: dict[str, str]) -> tuple[bytes, str]:
    boundary = "browser-boundary"
    parts = [
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n"
        ).encode()
        for name, value in fields.items()
    ]
    parts.append(
        (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="photo"; filename=""\r\n'
            "Content-Type: application/octet-stream\r\n\r\n\r\n"
            f"--{boundary}--\r\n"
        ).encode(),
    )
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


@pytest.mark.anyio
async def test_owner_only_edit_delete_and_positive_price(
    product_client: AsyncClient,
    product_app: FastAPI,
    db_session: AsyncSession,
) -> None:
    await signup_and_login(product_client, "alice")
    product_id = await create_product(product_client)
    async with AsyncClient(
        transport=ASGITransport(app=product_app, client=("127.0.0.1", 51001)),
        base_url="http://test",
        follow_redirects=False,
    ) as bob:
        await signup_and_login(bob, "bob")
        assert (await bob.get(f"/products/{product_id}/edit")).status_code == 404
        token = await csrf(bob, "/mypage")
        denied = await bob.post(
            f"/products/{product_id}/delete",
            data={"csrf_token": token},
        )
        assert denied.status_code == 404

    token = await csrf(product_client, f"/products/{product_id}/edit")
    invalid = await product_client.post(
        f"/products/{product_id}/edit",
        data={
            "name": "바뀌면 안 됨",
            "description": "설명",
            "point_price": "0",
            "csrf_token": token,
        },
        files={"photo": ("new.png", png_bytes(), "image/png")},
    )
    assert invalid.status_code == 422
    product = await db_session.scalar(select(Product).where(Product.id == product_id))
    assert product is not None
    assert product.name == "기계식 키보드"


@pytest.mark.anyio
async def test_owner_can_edit_and_delete_from_mine(
    product_client: AsyncClient,
    db_session: AsyncSession,
    media_dir: Path,
) -> None:
    await signup_and_login(product_client, "alice")
    product_id = await create_product(product_client)
    mine = await product_client.get("/products/mine")
    assert f'action="/products/{product_id}/delete"' in mine.text

    token = await csrf(product_client, f"/products/{product_id}/edit")
    payload, content_type = browser_empty_file_multipart(
        {
            "name": "수정한 키보드",
            "description": "수정한 설명",
            "point_price": "36000",
            "csrf_token": token,
        },
    )
    edited = await product_client.post(
        f"/products/{product_id}/edit",
        content=payload,
        headers={"Content-Type": content_type},
    )
    assert edited.status_code == 303
    product = await db_session.scalar(select(Product).where(Product.id == product_id))
    assert product is not None
    assert (product.name, product.point_price) == ("수정한 키보드", 36000)

    token = await csrf(product_client, "/products/mine")
    deleted = await product_client.post(
        f"/products/{product_id}/delete",
        data={"csrf_token": token},
    )
    assert deleted.status_code == 303
    assert (
        await db_session.scalar(select(Product).where(Product.id == product_id)) is None
    )
    assert media_files(media_dir) == []
