import zlib
from io import BytesIO
from pathlib import Path

from PIL import Image


def all_files(root: Path) -> list[Path]:
    return [path for path in root.rglob("*") if path.is_file()]


def image_bytes(image_format: str) -> bytes:
    output = BytesIO()
    Image.new("RGB", (2, 2), "green").save(output, image_format)
    return output.getvalue()


def progressive_jpeg_bytes() -> bytes:
    output = BytesIO()
    Image.new("RGB", (4, 4), "green").save(output, "JPEG", progressive=True)
    return output.getvalue()


def relocated_jpeg_eoi(payload: bytes) -> bytes:
    assert payload.endswith(b"\xff\xd9")
    return payload[:-2] + b"ARBITRARY-ASCII-TAIL!!!!" + payload[-2:]


def png_chunk(chunk_type: bytes, data: bytes = b"") -> bytes:
    body = chunk_type + data
    return len(data).to_bytes(4, "big") + body + zlib.crc32(body).to_bytes(4, "big")


def after_png_ihdr(payload: bytes, chunk: bytes) -> bytes:
    ihdr_end = 8 + 4 + 4 + 13 + 4
    return payload[:ihdr_end] + chunk + payload[ihdr_end:]


def duplicate_png_ihdr(payload: bytes) -> bytes:
    return after_png_ihdr(payload, payload[8:33])


def unknown_critical_png(payload: bytes) -> bytes:
    return after_png_ihdr(payload, png_chunk(b"RUST"))


def reserved_bit_png(payload: bytes) -> bytes:
    return after_png_ihdr(payload, png_chunk(b"rust"))


def invalid_crc_png(payload: bytes) -> bytes:
    chunk = png_chunk(b"ruSt", b"private")
    corrupted = chunk[:-1] + bytes([chunk[-1] ^ 0x01])
    return after_png_ihdr(payload, corrupted)


def duplicate_webp_image(payload: bytes) -> bytes:
    duplicated = payload + payload[12:]
    return duplicated[:4] + (len(duplicated) - 8).to_bytes(4, "little") + duplicated[8:]


def webp_with_padded_unknown_chunk(payload: bytes) -> bytes:
    chunk = b"ruSt" + (1).to_bytes(4, "little") + b"x\x00"
    extended = payload + chunk
    return extended[:4] + (len(extended) - 8).to_bytes(4, "little") + extended[8:]


def webp_with_nonzero_padding(payload: bytes) -> bytes:
    return webp_with_padded_unknown_chunk(payload)[:-1] + b"\x01"
