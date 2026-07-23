"""Typed environment configuration."""

from enum import StrEnum
from pathlib import Path
from typing import Annotated, ClassVar, Final, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_core import PydanticCustomError
from pydantic_settings import BaseSettings, SettingsConfigDict

DEVELOPMENT_SIGNING_KEY: Final = "development-only-secret-key-change-me"
SQLITE_PREFIX: Final = "sqlite+aiosqlite:///"
POSTGRESQL_PREFIX: Final = "postgresql+asyncpg://"
DATABASE_SCHEME_CODE: Final = "database_scheme"
DATABASE_SCHEME_MESSAGE: Final = (
    "database URL must use sqlite+aiosqlite or postgresql+asyncpg"
)
PRODUCTION_KEY_CODE: Final = "production_secret"
PRODUCTION_KEY_MESSAGE: Final = "production requires a non-development secret"
PRODUCTION_DATABASE_CODE: Final = "production_database"
PRODUCTION_DATABASE_MESSAGE: Final = "production requires postgresql+asyncpg"
PRODUCTION_COOKIE_CODE: Final = "production_cookie"
PRODUCTION_COOKIE_MESSAGE: Final = "production requires secure session cookies"


class Environment(StrEnum):
    """Supported deployment environments."""

    DEVELOPMENT = "development"
    PRODUCTION = "production"


class Settings(BaseSettings):
    """Validated configuration with secure production and local HTTP defaults."""

    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_prefix="APP_",
        extra="ignore",
        frozen=True,
    )

    environment: Environment = Environment.DEVELOPMENT
    secret_key: Annotated[SecretStr, Field(min_length=32)] = SecretStr(
        DEVELOPMENT_SIGNING_KEY,
    )
    database_url: str = f"{SQLITE_PREFIX}./app.db"
    session_cookie_name: Annotated[
        str,
        Field(min_length=1, pattern=r"^[A-Za-z0-9_-]+$"),
    ] = "tiny_session"
    session_https_only: bool = False
    allowed_hosts: Annotated[tuple[str, ...], Field(min_length=1)] = (
        "127.0.0.1",
        "localhost",
        "test",
        "testserver",
    )
    static_directory: Path = Path("static")
    media_directory: Path = Path("media")

    @model_validator(mode="before")
    @classmethod
    def production_cookie_defaults_to_secure(
        cls,
        values: dict[
            str,
            bool | str | SecretStr | Environment | Path | tuple[str, ...] | list[str],
        ],
    ) -> dict[
        str,
        bool | str | SecretStr | Environment | Path | tuple[str, ...] | list[str],
    ]:
        """Enable Secure cookies when production omits the environment override."""
        environment = values.get("environment", Environment.DEVELOPMENT)
        if (
            environment in (Environment.PRODUCTION, Environment.PRODUCTION.value)
            and "session_https_only" not in values
        ):
            return {**values, "session_https_only": True}
        return values

    @field_validator("database_url")
    @classmethod
    def database_scheme_is_supported(cls, value: str) -> str:
        """Accept only the two async database drivers used by the app."""
        if value.startswith((SQLITE_PREFIX, POSTGRESQL_PREFIX)):
            return value
        raise PydanticCustomError(
            DATABASE_SCHEME_CODE,
            DATABASE_SCHEME_MESSAGE,
        )

    @model_validator(mode="after")
    def production_is_safe(self) -> Self:
        """Reject development credentials and SQLite in production."""
        if self.environment is Environment.PRODUCTION:
            if self.secret_key.get_secret_value() == DEVELOPMENT_SIGNING_KEY:
                raise PydanticCustomError(
                    PRODUCTION_KEY_CODE,
                    PRODUCTION_KEY_MESSAGE,
                )
            if not self.database_url.startswith(POSTGRESQL_PREFIX):
                raise PydanticCustomError(
                    PRODUCTION_DATABASE_CODE,
                    PRODUCTION_DATABASE_MESSAGE,
                )
            if not self.session_https_only:
                raise PydanticCustomError(
                    PRODUCTION_COOKIE_CODE,
                    PRODUCTION_COOKIE_MESSAGE,
                )
        return self
