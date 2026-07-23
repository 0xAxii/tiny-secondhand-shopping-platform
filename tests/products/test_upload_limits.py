from io import BytesIO
from pathlib import Path

import pytest
from fastapi import UploadFile
from PIL import Image

from app.features.products.storage import (
    MAX_IMAGE_PIXELS,
    MAX_UPLOAD_BYTES,
    InvalidImageError,
    ProductStorage,
)
from tests.products.image_samples import all_files


@pytest.mark.anyio
async def test_oversize_overdimension_and_decompression_bomb_are_rejected(
    media_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = ProductStorage(media_dir)
    with pytest.raises(InvalidImageError):
        _ = await storage.stage(
            UploadFile(
                BytesIO(b"x" * (MAX_UPLOAD_BYTES + 1)),
                filename="huge.jpg",
            ),
        )

    image = Image.new("1", (5000, 4001))
    output = BytesIO()
    image.save(output, "PNG")
    with pytest.raises(InvalidImageError):
        _ = await storage.stage(
            UploadFile(BytesIO(output.getvalue()), filename="large.png"),
        )

    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1)
    bomb = BytesIO()
    Image.new("RGB", (2, 2)).save(bomb, "PNG")
    with pytest.raises(InvalidImageError):
        _ = await storage.stage(
            UploadFile(BytesIO(bomb.getvalue()), filename="bomb.png"),
        )
    assert MAX_IMAGE_PIXELS == 20_000_000
    assert all_files(media_dir) == []
