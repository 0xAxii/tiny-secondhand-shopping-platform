import os
import sys
from pathlib import Path

import anyio
import pytest
from sqlalchemy import inspect

from app.db import make_engine
from app.settings import Settings


@pytest.mark.anyio
async def test_staff_audit_migration_round_trip(tmp_path: Path) -> None:
    database = tmp_path / "migration.db"
    environment = os.environ.copy()
    environment["DATABASE_URL"] = f"sqlite+aiosqlite:///{database}"
    for command in (
        ("upgrade", "head"),
        ("downgrade", "0001_initial_schema"),
        ("upgrade", "head"),
    ):
        result = await anyio.run_process(
            [sys.executable, "-m", "alembic", *command],
            env=environment,
            check=False,
        )
        assert result.returncode == 0, result.stderr.decode()
    engine = make_engine(
        Settings.model_validate(
            {"database_url": f"sqlite+aiosqlite:///{database}"},
        ),
    )
    async with engine.connect() as connection:
        tables = await connection.run_sync(lambda sync: inspect(sync).get_table_names())
    assert "staff_audit" in tables
    await engine.dispose()
