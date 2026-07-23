from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi import UploadFile as FastAPIUploadFile
from httpx2 import ASGITransport, AsyncClient
from starlette.datastructures import UploadFile
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import PlainTextResponse

from app.features.products.storage import (
    InvalidImageError,
    ProductStorage,
)
from app.security.csrf import verify_csrf
from app.security.sessions import clear_and_issue_session
from app.settings import Settings
from tests.products.conftest import png_bytes
from tests.products.image_samples import (
    after_png_ihdr,
    all_files,
    duplicate_png_ihdr,
    duplicate_webp_image,
    image_bytes,
    invalid_crc_png,
    png_chunk,
    reserved_bit_png,
    unknown_critical_png,
    webp_with_nonzero_padding,
    webp_with_padded_unknown_chunk,
)


@pytest.mark.anyio
async def test_csrf_multipart_lifetime_and_denials() -> None:
    application = FastAPI()
    application.add_middleware(
        SessionMiddleware,
        secret_key=Settings().secret_key.get_secret_value(),
    )

    async def form(request: Request) -> PlainTextResponse:
        token = clear_and_issue_session(
            request,
            user_id=1,
            returned_session_version=0,
        )
        return PlainTextResponse(token)

    async def upload(request: Request) -> int:
        data = await request.form()
        photo = data["photo"]
        assert isinstance(photo, UploadFile)
        return len(await photo.read())

    application.add_api_route("/form", form, methods=["GET"])
    application.add_api_route(
        "/upload",
        upload,
        methods=["POST"],
        dependencies=[Depends(verify_csrf)],
    )
    async with AsyncClient(
        transport=ASGITransport(app=application),
        base_url="http://test",
    ) as client:
        token = (await client.get("/form")).text
        valid = await client.post(
            "/upload",
            data={"csrf_token": token},
            files={"photo": ("photo.png", b"readable", "image/png")},
        )
        missing = await client.post(
            "/upload",
            files={"photo": ("photo.png", b"readable", "image/png")},
        )
        wrong = await client.post(
            "/upload",
            data={"csrf_token": "wrong"},
            files={"photo": ("photo.png", b"readable", "image/png")},
        )
    assert valid.status_code == 200
    assert valid.json() == 8
    assert missing.status_code == wrong.status_code == 403


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("filename", "payload"),
    [
        ("forged.jpg", b"plain text"),
        ("polyglot.png", png_bytes() + b"<script>alert(1)</script>"),
        ("unsupported.gif", b"GIF89a"),
        ("../escape.png", png_bytes()),
    ],
)
async def test_invalid_upload_classes_leave_no_files(
    media_dir: Path,
    filename: str,
    payload: bytes,
) -> None:
    storage = ProductStorage(media_dir)
    with pytest.raises(InvalidImageError):
        _ = await storage.stage(
            FastAPIUploadFile(BytesIO(payload), filename=filename),
        )
    assert all_files(media_dir) == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("image_format", "filename", "expected_suffix"),
    [
        ("JPEG", "valid.jpeg", ".jpg"),
        ("PNG", "valid.png", ".png"),
        ("WEBP", "valid.webp", ".webp"),
    ],
)
async def test_normal_valid_formats_stage_with_canonical_suffix(
    media_dir: Path,
    image_format: str,
    filename: str,
    expected_suffix: str,
) -> None:
    staged = await ProductStorage(media_dir).stage(
        FastAPIUploadFile(
            BytesIO(image_bytes(image_format)),
            filename=filename,
        ),
    )
    assert staged.final_key.endswith(expected_suffix)
    assert [
        path.relative_to(media_dir).as_posix() for path in all_files(media_dir)
    ] == [
        staged.stage_key,
    ]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("image_format", "duplicate_marker"),
    [
        ("JPEG", b"\xff\xd9"),
        ("PNG", b"IEND\xaeB`\x82"),
    ],
)
async def test_duplicate_terminal_marker_polyglot_leaves_zero_files(
    media_dir: Path,
    image_format: str,
    duplicate_marker: bytes,
) -> None:
    payload = (
        image_bytes(image_format)
        + b"<script>arbitrary-bytes</script>"
        + duplicate_marker
    )
    with pytest.raises(InvalidImageError):
        _ = await ProductStorage(media_dir).stage(
            FastAPIUploadFile(BytesIO(payload), filename="attack.bin"),
        )
    assert all_files(media_dir) == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    "mutation",
    [duplicate_png_ihdr, unknown_critical_png, reserved_bit_png, invalid_crc_png],
)
async def test_malformed_png_chunk_grammar_leaves_zero_files(
    media_dir: Path,
    mutation: Callable[[bytes], bytes],
) -> None:
    payload = mutation(image_bytes("PNG"))
    with pytest.raises(InvalidImageError):
        _ = await ProductStorage(media_dir).stage(
            FastAPIUploadFile(BytesIO(payload), filename="attack.png"),
        )
    assert all_files(media_dir) == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    "mutation",
    [duplicate_webp_image, webp_with_nonzero_padding],
)
async def test_malformed_webp_chunk_layout_leaves_zero_files(
    media_dir: Path,
    mutation: Callable[[bytes], bytes],
) -> None:
    payload = mutation(image_bytes("WEBP"))
    with pytest.raises(InvalidImageError):
        _ = await ProductStorage(media_dir).stage(
            FastAPIUploadFile(BytesIO(payload), filename="attack.webp"),
        )
    assert all_files(media_dir) == []


@pytest.mark.anyio
async def test_libjpeg_extraneous_entropy_tail_leaves_zero_files(
    media_dir: Path,
) -> None:
    baseline = image_bytes("JPEG")
    payload = baseline[:-2] + b"ARBITRARY-ASCII-TAIL!!!!" + baseline[-2:]
    with pytest.raises(InvalidImageError):
        _ = await ProductStorage(media_dir).stage(
            FastAPIUploadFile(BytesIO(payload), filename="attack.jpg"),
        )
    assert all_files(media_dir) == []


@pytest.mark.anyio
async def test_valid_container_variants_are_accepted(media_dir: Path) -> None:
    variants = [
        (
            "private.png",
            after_png_ihdr(image_bytes("PNG"), png_chunk(b"ruSt", b"private")),
        ),
        ("padded.webp", webp_with_padded_unknown_chunk(image_bytes("WEBP"))),
    ]
    for filename, payload in variants:
        _ = await ProductStorage(media_dir).stage(
            FastAPIUploadFile(BytesIO(payload), filename=filename),
        )
    assert len(all_files(media_dir)) == len(variants)
