"""Exact container boundaries for supported product image formats."""

import zlib
from enum import StrEnum
from typing import Final

from app.features.products.jpeg import baseline_decoder_consumes_exactly

PNG_SIGNATURE: Final = b"\x89PNG\r\n\x1a\n"
PNG_CHUNK_OVERHEAD: Final = 12
PNG_CHUNK_TYPE_BYTES: Final = 4
PNG_IHDR_BYTES: Final = 13
PNG_KNOWN_CRITICAL: Final = frozenset({b"IHDR", b"PLTE", b"IDAT", b"IEND"})
PNG_MAX_CHUNK_LENGTH: Final = 0x7FFF_FFFF
WEBP_HEADER_BYTES: Final = 12
WEBP_CHUNK_HEADER_BYTES: Final = 8
WEBP_IMAGE_CHUNKS: Final = frozenset({b"VP8 ", b"VP8L"})
WEBP_VP8X_BYTES: Final = 10
WEBP_VP8X_RESERVED_MASK: Final = 0xC1
WEBP_VP8X_ANIMATION_FLAG: Final = 0x02
WEBP_VP8X_ALPHA_FLAG: Final = 0x10
JPEG_SOI: Final = b"\xff\xd8"
JPEG_MARKER_PREFIX: Final = 0xFF
JPEG_STUFFED_BYTE: Final = 0x00
JPEG_TEM: Final = 0x01
JPEG_SOF_MARKERS: Final = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
JPEG_SOI_MARKER: Final = 0xD8
JPEG_SOS: Final = 0xDA
JPEG_EOI: Final = 0xD9
JPEG_DNL: Final = 0xDC
JPEG_RST_START: Final = 0xD0
JPEG_RST_END: Final = 0xD7
JPEG_MIN_SEGMENT_LENGTH: Final = 2


class ImageFormat(StrEnum):
    """Supported decoded image container formats."""

    JPEG = "JPEG"
    PNG = "PNG"
    WEBP = "WEBP"


def exact_container_length(payload: bytes, image_format: ImageFormat) -> int | None:
    """Return the first format-defined container end."""
    readers = {
        ImageFormat.JPEG: _jpeg_length,
        ImageFormat.PNG: _png_length,
        ImageFormat.WEBP: _webp_length,
    }
    return readers[image_format](payload)


def _png_length(payload: bytes) -> int | None:
    chunks = _png_chunks(payload)
    if chunks is None:
        return None
    chunk_types = [chunk_type for chunk_type, _, _ in chunks]
    idat_positions = [
        position
        for position, chunk_type in enumerate(chunk_types)
        if chunk_type == b"IDAT"
    ]
    plte_positions = [
        position
        for position, chunk_type in enumerate(chunk_types)
        if chunk_type == b"PLTE"
    ]
    if (
        chunks[0][:2] != (b"IHDR", PNG_IHDR_BYTES)
        or chunk_types.count(b"IHDR") != 1
        or chunks[-1][:2] != (b"IEND", 0)
        or not idat_positions
        or idat_positions != list(range(idat_positions[0], idat_positions[-1] + 1))
        or len(plte_positions) > 1
        or (plte_positions and plte_positions[0] > idat_positions[0])
    ):
        return None
    return chunks[-1][2]


def _png_chunks(payload: bytes) -> list[tuple[bytes, int, int]] | None:
    if not payload.startswith(PNG_SIGNATURE):
        return None
    chunks: list[tuple[bytes, int, int]] = []
    cursor = len(PNG_SIGNATURE)
    while cursor < len(payload):
        if cursor + PNG_CHUNK_OVERHEAD > len(payload):
            return None
        chunk_length = int.from_bytes(payload[cursor : cursor + 4], "big")
        chunk_type = payload[cursor + 4 : cursor + 8]
        chunk_end = cursor + PNG_CHUNK_OVERHEAD + chunk_length
        if chunk_length > PNG_MAX_CHUNK_LENGTH or chunk_end > len(payload):
            return None
        data_end = cursor + 8 + chunk_length
        expected_crc = int.from_bytes(payload[data_end : data_end + 4], "big")
        if (
            not _valid_png_chunk_type(chunk_type)
            or zlib.crc32(payload[cursor + 4 : data_end]) != expected_crc
            or (chunk_type[0] & 0x20 == 0 and chunk_type not in PNG_KNOWN_CRITICAL)
        ):
            return None
        chunks.append((chunk_type, chunk_length, chunk_end))
        if chunk_type == b"IEND":
            return chunks
        cursor = chunk_end
    return None


def _valid_png_chunk_type(chunk_type: bytes) -> bool:
    return (
        len(chunk_type) == PNG_CHUNK_TYPE_BYTES
        and all(
            ord("A") <= value <= ord("Z") or ord("a") <= value <= ord("z")
            for value in chunk_type
        )
        and chunk_type[2] & 0x20 == 0
    )


def _webp_length(payload: bytes) -> int | None:
    chunks = _webp_chunks(payload)
    if chunks is None:
        return None
    chunk_types = [chunk_type for chunk_type, _, _ in chunks]
    image_positions = [
        position
        for position, chunk_type in enumerate(chunk_types)
        if chunk_type in WEBP_IMAGE_CHUNKS
    ]
    vp8x_positions = [
        position
        for position, chunk_type in enumerate(chunk_types)
        if chunk_type == b"VP8X"
    ]
    alpha_positions = [
        position
        for position, chunk_type in enumerate(chunk_types)
        if chunk_type == b"ALPH"
    ]
    if (
        len(image_positions) != 1
        or len(vp8x_positions) > 1
        or (vp8x_positions and vp8x_positions[0] != 0)
        or len(alpha_positions) > 1
        or any(chunk_type in (b"ANIM", b"ANMF") for chunk_type in chunk_types)
    ):
        return None
    image_position = image_positions[0]
    image_type = chunk_types[image_position]
    vp8x_flags = chunks[0][2][0] if vp8x_positions else 0
    if (
        vp8x_flags & (WEBP_VP8X_RESERVED_MASK | WEBP_VP8X_ANIMATION_FLAG)
        or (vp8x_positions and len(chunks[0][2]) != WEBP_VP8X_BYTES)
        or (
            alpha_positions
            and (
                alpha_positions[0] > image_position
                or image_type != b"VP8 "
                or not vp8x_flags & WEBP_VP8X_ALPHA_FLAG
            )
        )
    ):
        return None
    return len(payload)


def _webp_chunks(payload: bytes) -> list[tuple[bytes, int, bytes]] | None:
    if (
        len(payload) < WEBP_HEADER_BYTES
        or payload[:4] != b"RIFF"
        or payload[8:12] != b"WEBP"
    ):
        return None
    declared_end = int.from_bytes(payload[4:8], "little") + 8
    if declared_end != len(payload):
        return None
    chunks: list[tuple[bytes, int, bytes]] = []
    cursor = WEBP_HEADER_BYTES
    while cursor < declared_end:
        if cursor + WEBP_CHUNK_HEADER_BYTES > declared_end:
            return None
        chunk_type = payload[cursor : cursor + 4]
        chunk_length = int.from_bytes(payload[cursor + 4 : cursor + 8], "little")
        data_start = cursor + WEBP_CHUNK_HEADER_BYTES
        data_end = data_start + chunk_length
        padded_end = data_end + (chunk_length & 1)
        if padded_end > declared_end or (
            padded_end != data_end and payload[data_end] != 0
        ):
            return None
        chunks.append((chunk_type, chunk_length, payload[data_start:data_end]))
        cursor = padded_end
    return chunks if cursor == declared_end else None


def _jpeg_length(payload: bytes) -> int | None:
    if not payload.startswith(JPEG_SOI):
        return None
    cursor = len(JPEG_SOI)
    in_scan = False
    frame_marker: int | None = None
    scan_count = 0
    while cursor < len(payload):
        marker_from_scan = in_scan
        marker, cursor = (
            _next_scan_marker(payload, cursor)
            if in_scan
            else _next_marker(payload, cursor)
        )
        in_scan = False
        if marker is None:
            break
        if marker == JPEG_EOI:
            return (
                cursor
                if baseline_decoder_consumes_exactly(
                    payload,
                    frame_marker=frame_marker,
                    scan_count=scan_count,
                )
                else None
            )
        if marker in (JPEG_STUFFED_BYTE, JPEG_SOI_MARKER):
            break
        if marker == JPEG_TEM or JPEG_RST_START <= marker <= JPEG_RST_END:
            continue
        if marker in JPEG_SOF_MARKERS and frame_marker is not None:
            break
        frame_marker = marker if marker in JPEG_SOF_MARKERS else frame_marker
        scan_count += int(marker == JPEG_SOS)
        segment_end = _segment_end(payload, cursor)
        if segment_end is None:
            break
        cursor = segment_end
        in_scan = marker == JPEG_SOS or (marker_from_scan and marker == JPEG_DNL)
    return None


def _segment_end(payload: bytes, cursor: int) -> int | None:
    if cursor + JPEG_MIN_SEGMENT_LENGTH > len(payload):
        return None
    segment_length = int.from_bytes(
        payload[cursor : cursor + JPEG_MIN_SEGMENT_LENGTH],
        "big",
    )
    segment_end = cursor + segment_length
    if segment_length < JPEG_MIN_SEGMENT_LENGTH or segment_end > len(payload):
        return None
    return segment_end


def _next_marker(payload: bytes, cursor: int) -> tuple[int | None, int]:
    if cursor >= len(payload) or payload[cursor] != JPEG_MARKER_PREFIX:
        return None, cursor
    while cursor < len(payload) and payload[cursor] == JPEG_MARKER_PREFIX:
        cursor += 1
    if cursor >= len(payload):
        return None, cursor
    return payload[cursor], cursor + 1


def _next_scan_marker(payload: bytes, cursor: int) -> tuple[int | None, int]:
    while cursor < len(payload):
        if payload[cursor] != JPEG_MARKER_PREFIX:
            cursor += 1
            continue
        marker, cursor = _next_marker(payload, cursor)
        if marker is None:
            return None, cursor
        if marker == JPEG_STUFFED_BYTE or JPEG_RST_START <= marker <= JPEG_RST_END:
            continue
        return marker, cursor
    return None, cursor
