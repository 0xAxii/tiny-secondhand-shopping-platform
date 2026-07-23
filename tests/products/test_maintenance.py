from datetime import UTC, datetime, timedelta
from os import utime
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.products.maintenance import scan
from app.models import Product
from tests.conftest import UserFactory


def prepare_media(media_dir: Path) -> Path:
    media_dir.mkdir(parents=True)
    _ = (media_dir / "orphan.png").write_bytes(b"orphan")
    stage = media_dir / ".staging" / "stale.part"
    stage.parent.mkdir()
    _ = stage.write_bytes(b"stale")
    return stage


@pytest.mark.anyio
async def test_scan_apply_deletes_only_stale_and_unreferenced(
    db_session: AsyncSession,
    user_factory: UserFactory,
    media_dir: Path,
) -> None:
    seller = await user_factory.create()
    stage = prepare_media(media_dir)
    product = Product(
        seller_id=seller.id,
        name="missing",
        description="missing",
        point_price=1,
        photo_key="missing.png",
    )
    db_session.add(product)
    await db_session.commit()
    old = datetime.now(UTC) - timedelta(days=2)
    utime(stage, (old.timestamp(), old.timestamp()))

    before = await scan(db_session, media_dir, apply=False, now=datetime.now(UTC))
    applied = await scan(db_session, media_dir, apply=True, now=datetime.now(UTC))
    after = await scan(db_session, media_dir, apply=False, now=datetime.now(UTC))
    assert before.stale_staging == (".staging/stale.part",)
    assert before.unreferenced_files == ("orphan.png",)
    assert before.missing_files == ("missing.png",)
    assert applied.deleted == (".staging/stale.part", "orphan.png")
    assert after.stale_staging == after.unreferenced_files == ()
    assert after.missing_files == ("missing.png",)
    assert product.photo_key == "missing.png"
