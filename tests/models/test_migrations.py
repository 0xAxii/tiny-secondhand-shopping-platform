import tomllib
from pathlib import Path

from app.models import Base

EXPECTED_TABLES = {
    "login_throttle",
    "message",
    "product",
    "report",
    "staff_audit",
    "transfer",
    "user",
}


def test_metadata_has_expected_constrained_tables() -> None:
    assert set(Base.metadata.tables) == EXPECTED_TABLES
    for table in Base.metadata.tables.values():
        assert all(constraint.name for constraint in table.constraints)
        assert all(index.name for index in table.indexes)


def test_report_has_cross_dialect_conditional_unique_indexes() -> None:
    for name in ("uq_report_reporter_user", "uq_report_reporter_product"):
        index = next(
            index
            for index in Base.metadata.tables["report"].indexes
            if str(index.name) == name
        )
        assert index.unique
        assert index.dialect_options["sqlite"]["where"] is not None
        assert index.dialect_options["postgresql"]["where"] is not None


def test_ruff_resolves_types_as_an_app_module() -> None:
    config = tomllib.loads(Path("pyproject.toml").read_text())
    assert config["tool"]["ruff"]["src"] == ["."]
