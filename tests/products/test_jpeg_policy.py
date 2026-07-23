from io import BytesIO
from pathlib import Path

import pytest
from fastapi import UploadFile
from httpx2 import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.products.storage import InvalidImageError, ProductStorage
from app.models import Product
from tests.products.conftest import csrf, signup_and_login
from tests.products.image_samples import (
    all_files,
    image_bytes,
    progressive_jpeg_bytes,
    relocated_jpeg_eoi,
)


@pytest.mark.anyio
@pytest.mark.parametrize("variant", ["normal", "relocated-eoi"])
async def test_progressive_jpeg_is_rejected_without_storage_residue(
    media_dir: Path,
    variant: str,
) -> None:
    progressive = progressive_jpeg_bytes()
    payload = (
        relocated_jpeg_eoi(progressive) if variant == "relocated-eoi" else progressive
    )
    with pytest.raises(InvalidImageError):
        _ = await ProductStorage(media_dir).stage(
            UploadFile(BytesIO(payload), filename="progressive.jpg"),
        )
    assert all_files(media_dir) == []


@pytest.mark.anyio
async def test_baseline_jpeg_is_accepted(media_dir: Path) -> None:
    payload = image_bytes("JPEG")
    staged = await ProductStorage(media_dir).stage(
        UploadFile(BytesIO(payload), filename="baseline.jpg"),
    )
    assert staged.final_key.endswith(".jpg")
    assert ProductStorage(media_dir).path(staged.stage_key).read_bytes() == payload


@pytest.mark.anyio
async def test_progressive_relocated_eoi_route_leaves_no_residue(
    product_client: AsyncClient,
    db_session: AsyncSession,
    media_dir: Path,
) -> None:
    await signup_and_login(product_client, "alice")
    before_rows = await db_session.scalar(select(func.count()).select_from(Product))
    before_files = all_files(media_dir)
    token = await csrf(product_client, "/products/new")
    response = await product_client.post(
        "/products/new",
        data={
            "name": "거부할 상품",
            "description": "progressive JPEG 경계 회귀 검사",
            "point_price": "1000",
            "csrf_token": token,
        },
        files={
            "photo": (
                "progressive.jpg",
                relocated_jpeg_eoi(progressive_jpeg_bytes()),
                "image/jpeg",
            ),
        },
    )
    await db_session.rollback()
    after_rows = await db_session.scalar(select(func.count()).select_from(Product))
    assert response.status_code == 422
    assert "올바른 사진을 선택해 주세요." in response.text
    assert after_rows == before_rows
    assert all_files(media_dir) == before_files == []
