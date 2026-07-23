"""Scan private product media without mutating database rows."""

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Final

import anyio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SESSION_FACTORY
from app.models import Product
from app.settings import Settings

STALE_AFTER: Final = timedelta(hours=24)


@dataclass(frozen=True, slots=True)
class ScanReceipt:
    """Auditable relative-key inventory and deletion receipt."""

    stale_staging: tuple[str, ...]
    unreferenced_files: tuple[str, ...]
    missing_files: tuple[str, ...]
    deleted: tuple[str, ...]


class Arguments(argparse.Namespace):
    """Typed maintenance command arguments."""

    apply: bool = False


def _media_files(media_directory: Path) -> tuple[Path, ...]:
    return (
        tuple(path for path in media_directory.rglob("*") if path.is_file())
        if media_directory.exists()
        else ()
    )


def _delete_files(media_directory: Path, keys: tuple[str, ...]) -> None:
    for key in keys:
        (media_directory / key).unlink(missing_ok=True)


async def scan(
    session: AsyncSession,
    media_directory: Path,
    *,
    apply: bool,
    now: datetime,
) -> ScanReceipt:
    """Inventory media drift and optionally delete safe orphan classes."""
    referenced = set((await session.scalars(select(Product.photo_key))).all())
    files = _media_files(media_directory)
    cutoff = now.timestamp() - STALE_AFTER.total_seconds()
    stale = tuple(
        sorted(
            path.relative_to(media_directory).as_posix()
            for path in files
            if ".staging" in path.relative_to(media_directory).parts
            and path.stat().st_mtime < cutoff
        ),
    )
    finals = {
        path.relative_to(media_directory).as_posix()
        for path in files
        if ".staging" not in path.relative_to(media_directory).parts
    }
    unreferenced = tuple(sorted(finals - referenced))
    missing = tuple(
        sorted(key for key in referenced if not (media_directory / key).is_file()),
    )
    deleted: tuple[str, ...] = ()
    if apply:
        deleted = tuple(sorted((*stale, *unreferenced)))
        _delete_files(media_directory, deleted)
    return ScanReceipt(stale, unreferenced, missing, deleted)


async def _run(*, apply: bool) -> ScanReceipt:
    settings = Settings()
    async with SESSION_FACTORY() as session:
        return await scan(
            session,
            settings.media_directory,
            apply=apply,
            now=datetime.now(UTC),
        )


def main() -> None:
    """Run the scanner and emit exactly one JSON receipt."""
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    scan_parser = subparsers.add_parser("scan")
    _ = scan_parser.add_argument("--json", action="store_true", required=True)
    _ = scan_parser.add_argument("--apply", action="store_true")
    arguments = parser.parse_args(namespace=Arguments())
    receipt = anyio.run(partial(_run, apply=arguments.apply))
    _ = sys.stdout.write(f"{json.dumps(asdict(receipt), sort_keys=True)}\n")


if __name__ == "__main__":
    main()
