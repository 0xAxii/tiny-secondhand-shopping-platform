"""Strict Pillow JPEG decoder consumption."""

from dataclasses import dataclass
from io import BytesIO
from typing import Final, Protocol, TypeIs, runtime_checkable

from PIL import Image

STRICT_TAIL_BYTES: Final = 512
BASELINE_SEQUENTIAL_DCT: Final = 0xC0
JPEG_DECODER_ARG_COUNT: Final = 2

type _RawDecoderArgs = tuple[str | bytes | int, ...] | str | None


class _ImageCore(Protocol):
    """Pillow core operation required by the decoder."""

    def __getitem__(self, index: int) -> float | tuple[int, ...] | None: ...


@runtime_checkable
class _Decoder(Protocol):
    """Native decoder operations used by the consumption guard."""

    pulls_fd: bool

    def setimage(
        self,
        image: _ImageCore,
        extents: tuple[int, int, int, int],
    ) -> None: ...

    def decode(self, payload: bytes) -> tuple[int, int]: ...

    def cleanup(self) -> None: ...


@runtime_checkable
class _DecoderFactory(Protocol):
    """Construct a native JPEG decoder from normalized arguments."""

    def __call__(
        self,
        mode: str,
        raw_mode: str,
        jpeg_mode: str,
    ) -> _Decoder: ...


@runtime_checkable
class _PillowCore(Protocol):
    """Pillow codec factory exposed by its core module."""

    jpeg_decoder: _DecoderFactory


class _Tile(Protocol):
    """Normalized JPEG tile metadata."""

    args: _RawDecoderArgs
    codec_name: str
    extents: tuple[int, int, int, int] | None
    offset: int


@runtime_checkable
class _JpegImage(Protocol):
    """Pillow JPEG state consumed by the native adapter."""

    decoderconfig: tuple[int, ...]
    im: _ImageCore
    mode: str
    tile: list[_Tile]

    def load_prepare(self) -> None: ...


@dataclass(frozen=True, slots=True)
class _DecoderContext:
    """Validated native decoder and its payload offset."""

    decoder: _Decoder
    offset: int


def _is_decoder_args(
    value: _RawDecoderArgs,
) -> TypeIs[tuple[str, str]]:
    return (
        isinstance(value, tuple)
        and len(value) == JPEG_DECODER_ARG_COUNT
        and all(isinstance(item, str) for item in value)
    )


def _decoder_context(image: Image.Image) -> _DecoderContext | None:
    if not isinstance(image, _JpegImage):
        return None
    if len(image.tile) != 1:
        return None
    tile = image.tile[0]
    if not _is_decoder_args(tile.args):
        return None
    raw_mode, jpeg_mode = tile.args
    extents = tile.extents
    if (
        image.decoderconfig
        or extents is None
        or not isinstance(Image.core, _PillowCore)
    ):
        return None
    image.load_prepare()
    decoder = Image.core.jpeg_decoder(image.mode, raw_mode, jpeg_mode)
    decoder.setimage(image.im, extents)
    if decoder.pulls_fd:
        decoder.cleanup()
        return None
    return _DecoderContext(decoder=decoder, offset=tile.offset)


def _consumes_exactly(context: _DecoderContext, payload: bytes) -> bool:
    strict_start = max(context.offset, len(payload) - STRICT_TAIL_BYTES)
    buffered = payload[context.offset : strict_start]
    try:
        if buffered:
            consumed, _ = context.decoder.decode(buffered)
            if consumed < 0:
                return False
            buffered = buffered[consumed:]
        for end in range(strict_start + 1, len(payload) + 1):
            buffered += payload[end - 1 : end]
            consumed, status = context.decoder.decode(buffered)
            if consumed < 0:
                return status >= 0 and end == len(payload)
            buffered = buffered[consumed:]
        return False
    finally:
        context.decoder.cleanup()


def decoder_consumes_exactly(payload: bytes) -> bool:
    """Require Pillow's native JPEG decoder to finish at the final byte."""
    with Image.open(BytesIO(payload)) as image:
        context = _decoder_context(image)
        return context is not None and _consumes_exactly(context, payload)


def baseline_decoder_consumes_exactly(
    payload: bytes,
    *,
    frame_marker: int | None,
    scan_count: int,
) -> bool:
    """Accept only single-scan baseline JPEG with exact native consumption."""
    return (
        frame_marker == BASELINE_SEQUENTIAL_DCT
        and scan_count == 1
        and decoder_consumes_exactly(payload)
    )
