from pathlib import Path
from typing import Final, override

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.products.schemas import ProductInput
from app.features.products.service import (
    ProductCommitError,
    ProductPromotionError,
    create_product,
    delete_product,
    update_product,
)
from app.features.products.storage import ProductStorage, StagedPhoto
from app.models import Product
from tests.conftest import UserFactory

PROMOTION_FAILURE: Final = "forced promotion failure"
UNLINK_FAILURE: Final = "forced unlink failure"
COMMIT_FAILURE: Final = "forced commit failure"


def write_file(root: Path, key: str, payload: bytes) -> Path:
    path = root / key
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_bytes(payload)
    return path


def file_names(root: Path) -> list[str]:
    return sorted(path.name for path in root.rglob("*") if path.is_file())


class FailingPromotionStorage(ProductStorage):
    @override
    def promote(self, staged: StagedPhoto) -> None:
        _ = staged
        raise OSError(PROMOTION_FAILURE)


class FailingUnlinkStorage(ProductStorage):
    @override
    def unlink(self, key: str) -> None:
        _ = key
        raise OSError(UNLINK_FAILURE)


def staged_photo(media_dir: Path, key: str = "new.png") -> StagedPhoto:
    stage_key = ".staging/new.part"
    _ = write_file(media_dir, stage_key, b"new")
    return StagedPhoto(stage_key=stage_key, final_key=key, media_type="image/png")


@pytest.mark.anyio
async def test_create_commit_failure_removes_stage_and_row(
    db_session: AsyncSession,
    user_factory: UserFactory,
    media_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seller = await user_factory.create()
    await db_session.commit()

    async def fail_commit(_session: AsyncSession) -> None:
        raise SQLAlchemyError(COMMIT_FAILURE)

    monkeypatch.setattr(AsyncSession, "commit", fail_commit)
    with pytest.raises(ProductCommitError):
        _ = await create_product(
            db_session,
            seller,
            ProductInput(name="name", description="description", point_price=1),
            staged_photo(media_dir),
            ProductStorage(media_dir),
        )
    assert await db_session.scalar(select(Product)) is None
    assert file_names(media_dir) == []


@pytest.mark.anyio
async def test_create_promotion_failure_removes_row_and_files(
    db_session: AsyncSession,
    user_factory: UserFactory,
    media_dir: Path,
) -> None:
    seller = await user_factory.create()
    await db_session.commit()
    storage = FailingPromotionStorage(media_dir)
    with pytest.raises(ProductPromotionError):
        _ = await create_product(
            db_session,
            seller,
            ProductInput(name="name", description="description", point_price=1),
            staged_photo(media_dir),
            storage,
        )
    assert await db_session.scalar(select(Product)) is None
    assert file_names(media_dir) == []


@pytest.mark.anyio
async def test_update_promotion_failure_restores_exact_old_state(
    db_session: AsyncSession,
    user_factory: UserFactory,
    media_dir: Path,
) -> None:
    seller = await user_factory.create()
    old = write_file(media_dir, "old.png", b"old")
    product = Product(
        seller_id=seller.id,
        name="old",
        description="old description",
        point_price=2,
        photo_key="old.png",
    )
    db_session.add(product)
    await db_session.commit()

    with pytest.raises(ProductPromotionError):
        _ = await update_product(
            db_session,
            product,
            ProductInput(name="new", description="new description", point_price=3),
            staged_photo(media_dir),
            FailingPromotionStorage(media_dir),
        )
    await db_session.refresh(product)
    state = (product.name, product.description, product.point_price, product.photo_key)
    assert state == ("old", "old description", 2, "old.png")
    assert old.read_bytes() == b"old"
    assert file_names(media_dir) == ["old.png"]


@pytest.mark.anyio
async def test_delete_unlink_failure_commits_row_removal_and_leaves_orphan(
    db_session: AsyncSession,
    user_factory: UserFactory,
    media_dir: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    seller = await user_factory.create()
    _ = write_file(media_dir, "orphan.png", b"orphan")
    product = Product(
        seller_id=seller.id,
        name="old",
        description="old",
        point_price=1,
        photo_key="orphan.png",
    )
    db_session.add(product)
    await db_session.commit()
    await delete_product(db_session, product, FailingUnlinkStorage(media_dir))
    assert await db_session.scalar(select(Product)) is None
    assert (media_dir / "orphan.png").exists()
    assert "product.file_orphaned" in caplog.text
