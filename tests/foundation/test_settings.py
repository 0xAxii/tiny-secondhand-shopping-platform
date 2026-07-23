import pytest
from pydantic import ValidationError

from app.settings import Environment, Settings


def test_development_defaults_to_local_sqlite() -> None:
    settings = Settings()

    assert settings.environment is Environment.DEVELOPMENT
    assert settings.database_url == "sqlite+aiosqlite:///./app.db"
    assert settings.session_https_only is False


@pytest.mark.parametrize(
    ("secret_key", "database_url"),
    [
        (
            "development-only-secret-key-change-me",
            "postgresql+asyncpg://user:pass@localhost/app",
        ),
        ("short", "postgresql+asyncpg://user:pass@localhost/app"),
        ("a-secure-production-secret-key-1234567890", "sqlite+aiosqlite:///./app.db"),
    ],
)
def test_production_rejects_unsafe_configuration(
    secret_key: str,
    database_url: str,
) -> None:
    with pytest.raises(ValidationError):
        _ = Settings.model_validate(
            {
                "environment": "production",
                "secret_key": secret_key,
                "database_url": database_url,
            },
        )


def test_production_defaults_to_secure_session_cookie_when_omitted() -> None:
    settings = Settings.model_validate(
        {
            "environment": "production",
            "secret_key": "a-secure-production-secret-key-1234567890",
            "database_url": "postgresql+asyncpg://user:pass@localhost/app",
            "allowed_hosts": ("market.example",),
        },
    )

    assert settings.session_https_only is True


def test_production_rejects_explicit_insecure_session_cookie() -> None:
    with pytest.raises(ValidationError) as rejected:
        _ = Settings.model_validate(
            {
                "environment": "production",
                "secret_key": "a-secure-production-secret-key-1234567890",
                "database_url": "postgresql+asyncpg://user:pass@localhost/app",
                "session_https_only": False,
                "allowed_hosts": ("market.example",),
            },
        )

    assert rejected.value.errors()[0]["type"] == "production_cookie"


def test_production_accepts_explicit_secure_session_cookie() -> None:
    settings = Settings.model_validate(
        {
            "environment": "production",
            "secret_key": "a-secure-production-secret-key-1234567890",
            "database_url": "postgresql+asyncpg://user:pass@localhost/app",
            "session_https_only": True,
        },
    )

    assert settings.environment is Environment.PRODUCTION
    assert settings.database_url.startswith("postgresql+asyncpg://")
    assert settings.session_https_only is True


def test_settings_reject_malformed_environment_and_database_url() -> None:
    with pytest.raises(ValidationError):
        _ = Settings.model_validate({"environment": "preview"})
    with pytest.raises(ValidationError):
        _ = Settings.model_validate({"database_url": "not-a-database-url"})
