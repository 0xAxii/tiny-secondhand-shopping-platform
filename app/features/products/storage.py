"""Bounded image validation and private media storage."""

import warnings
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import Final, override
from uuid import uuid4

from PIL import Image, UnidentifiedImageError
from starlette.datastructures import UploadFile

from app.features.products.containers import ImageFormat, exact_container_length

MAX_UPLOAD_BYTES: Final = 5 * 1024 * 1024
MAX_IMAGE_PIXELS: Final = 20_000_000
READ_CHUNK_BYTES: Final = 64 * 1024
UNSAFE_FILENAME: Final = "unsafe filename"
TOO_LARGE: Final = "image exceeds 5 MiB"
UNSAFE_KEY: Final = "unsafe storage key"
EMPTY_UPLOAD: Final = "empty upload"
UNSUPPORTED_FORMAT: Final = "unsupported image format"
TOO_MANY_PIXELS: Final = "image exceeds 20 megapixels"
INVALID_DATA: Final = "invalid image data"
TRAILING_DATA: Final = "image container length mismatch"
FORMAT_DETAILS: Final = {
    ImageFormat.JPEG: (".jpg", "image/jpeg"),
    ImageFormat.PNG: (".png", "image/png"),
    ImageFormat.WEBP: (".webp", "image/webp"),
}
MEDIA_TYPES: Final = {
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


@dataclass(frozen=True, slots=True)
class InvalidImageError(Exception):
    """An upload failed the image boundary."""

    reason: str

    @override
    def __str__(self) -> str:
        """Return the stable boundary failure reason."""
        return self.reason


@dataclass(frozen=True, slots=True)
class StagedPhoto:
    """Generated private keys for one validated upload."""

    stage_key: str
    final_key: str
    media_type: str


class ProductStorage:
    """Filesystem operations rooted under one configured media directory."""

    def __init__(self, root: Path) -> None:
        """Root all operations below the configured private directory."""
        self.root: Path
        self.root = root

    async def stage(self, upload: UploadFile) -> StagedPhoto:
        """Stream, validate, and stage an image under generated keys."""
        try:
            if upload.filename is not None and (
                PurePosixPath(upload.filename).name != upload.filename
                or "\\" in upload.filename
            ):
                raise InvalidImageError(UNSAFE_FILENAME)
            payload = bytearray()
            while chunk := await upload.read(READ_CHUNK_BYTES):
                payload.extend(chunk)
                if len(payload) > MAX_UPLOAD_BYTES:
                    raise InvalidImageError(TOO_LARGE)
            image_format = self._validated_format(bytes(payload))
            extension, media_type = FORMAT_DETAILS[image_format]
            identifier = uuid4().hex
            staged = StagedPhoto(
                stage_key=f".staging/{identifier}.part",
                final_key=f"{identifier}{extension}",
                media_type=media_type,
            )
            path = self.path(staged.stage_key)
            path.parent.mkdir(parents=True, exist_ok=True)
            _ = path.write_bytes(payload)
            return staged
        finally:
            await upload.close()

    def promote(self, staged: StagedPhoto) -> None:
        """Atomically move a validated stage to its final generated key."""
        final = self.path(staged.final_key)
        final.parent.mkdir(parents=True, exist_ok=True)
        _ = self.path(staged.stage_key).replace(final)

    def unlink(self, key: str) -> None:
        """Remove a generated media key when present."""
        self.path(key).unlink(missing_ok=True)

    def cleanup(self, *keys: str) -> None:
        """Best-effort cleanup for known generated keys."""
        for key in keys:
            self.unlink(key)
        staging = self.root / ".staging"
        if staging.exists() and not any(staging.iterdir()):
            staging.rmdir()

    def path(self, key: str) -> Path:
        """Resolve only safe relative storage keys below the configured root."""
        relative = PurePosixPath(key)
        if relative.is_absolute() or ".." in relative.parts:
            raise InvalidImageError(UNSAFE_KEY)
        return self.root.joinpath(*relative.parts)

    def media_type(self, key: str) -> str:
        """Return the canonical response type for a generated final key."""
        return MEDIA_TYPES.get(PurePosixPath(key).suffix, "application/octet-stream")

    def dimensions(self, key: str) -> tuple[int, int] | None:
        """Read exact intrinsic dimensions from a validated stored image."""
        try:
            with Image.open(self.path(key)) as image:
                return image.size
        except FileNotFoundError:
            return None

    @staticmethod
    def _validated_format(payload: bytes) -> ImageFormat:
        if not payload:
            raise InvalidImageError(EMPTY_UPLOAD)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(BytesIO(payload)) as image:
                    if image.format is None:
                        raise InvalidImageError(UNSUPPORTED_FORMAT)
                    try:
                        image_format = ImageFormat(image.format)
                    except ValueError as error:
                        raise InvalidImageError(UNSUPPORTED_FORMAT) from error
                    width, height = image.size
                    if width * height > MAX_IMAGE_PIXELS:
                        raise InvalidImageError(TOO_MANY_PIXELS)
                    image.verify()
                with Image.open(BytesIO(payload)) as decoded:
                    _ = decoded.load()
        except (
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
            UnidentifiedImageError,
            OSError,
            SyntaxError,
        ) as error:
            raise InvalidImageError(INVALID_DATA) from error
        ProductStorage._reject_trailing_payload(payload, image_format)
        return image_format

    @staticmethod
    def _reject_trailing_payload(
        payload: bytes,
        image_format: ImageFormat,
    ) -> None:
        if exact_container_length(payload, image_format) != len(payload):
            raise InvalidImageError(TRAILING_DATA)
