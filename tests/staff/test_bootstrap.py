import os
import subprocess
import sys
from pathlib import Path

import anyio
import pytest
from pwdlib import PasswordHash
from sqlalchemy import func, select

from app.db import make_engine, make_session_factory
from app.models import User
from app.settings import Settings


async def run_bootstrap(
    database: Path,
    username: str | None,
    password: str | None,
) -> subprocess.CompletedProcess[bytes]:
    environment = os.environ.copy()
    environment["APP_DATABASE_URL"] = f"sqlite+aiosqlite:///{database}"
    if username is None:
        _ = environment.pop("STAFF_USERNAME", None)
    else:
        environment["STAFF_USERNAME"] = username
    if password is None:
        _ = environment.pop("STAFF_PASSWORD", None)
    else:
        environment["STAFF_PASSWORD"] = password
    return await anyio.run_process(
        [sys.executable, "-m", "app.bootstrap_staff"],
        env=environment,
        check=False,
    )


@pytest.mark.anyio
async def test_bootstrap_hashes_once_and_refuses_missing_weak_or_existing(
    tmp_path: Path,
) -> None:
    database = tmp_path / "bootstrap.db"
    migration_env = os.environ.copy()
    migration_env["DATABASE_URL"] = f"sqlite+aiosqlite:///{database}"
    assert (
        await anyio.run_process(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            env=migration_env,
            check=False,
        )
    ).returncode == 0
    for username, password in (
        (None, None),
        ("operator", "weak"),
    ):
        result = await run_bootstrap(database, username, password)
        assert result.returncode != 0
        assert b"weak" not in result.stdout + result.stderr
    result = await run_bootstrap(database, "operator", "Staff-pass-2026!")
    assert result.returncode == 0
    assert b"Staff-pass-2026!" not in result.stdout + result.stderr
    assert (
        await run_bootstrap(database, "operator", "Other-pass-2026!")
    ).returncode != 0

    engine = make_engine(
        Settings.model_validate(
            {"database_url": f"sqlite+aiosqlite:///{database}"},
        ),
    )
    async with make_session_factory(engine)() as session:
        assert await session.scalar(select(func.count()).select_from(User)) == 1
        user = await session.scalar(select(User))
        assert user is not None
        assert user.is_staff
        assert user.is_active
        assert PasswordHash.recommended().verify("Staff-pass-2026!", user.password_hash)
    await engine.dispose()
