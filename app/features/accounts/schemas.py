"""Validated account form boundaries."""

import re
from typing import Annotated, ClassVar, Final

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)
from pydantic_core import PydanticCustomError

USERNAME_PATTERN = re.compile(r"^[a-z0-9_]{3,30}$")
USERNAME_ERROR_CODE = "username"
USERNAME_ERROR_MESSAGE = (
    "Username must be 3-30 lowercase letters, numbers, or underscores"
)
CREDENTIAL_MIN_LENGTH = 12
CREDENTIAL_MAX_LENGTH: Final = 128
CREDENTIAL_ERROR_CODE = "password_policy"
CREDENTIAL_ERROR_MESSAGE = "Use 12+ characters with upper, lower, number, and symbol"
CREDENTIAL_REUSE_CODE = "password_reuse"
CREDENTIAL_REUSE_MESSAGE = "New password must differ from the current password"


def normalize_username(value: str) -> str:
    """Canonicalize a username before uniqueness or throttle checks."""
    normalized = value.strip().lower()
    if USERNAME_PATTERN.fullmatch(normalized) is None:
        raise PydanticCustomError(
            USERNAME_ERROR_CODE,
            USERNAME_ERROR_MESSAGE,
        )
    return normalized


def validate_password(value: str) -> str:
    """Require a practical multi-class password with at least 12 characters."""
    character_classes = (
        any(character.islower() for character in value),
        any(character.isupper() for character in value),
        any(character.isdigit() for character in value),
        any(not character.isalnum() for character in value),
    )
    if len(value) < CREDENTIAL_MIN_LENGTH or not all(character_classes):
        raise PydanticCustomError(
            CREDENTIAL_ERROR_CODE,
            CREDENTIAL_ERROR_MESSAGE,
        )
    return value


Username = Annotated[str, AfterValidator(normalize_username)]
Password = Annotated[str, Field(min_length=1, max_length=CREDENTIAL_MAX_LENGTH)]
StrongPassword = Annotated[
    str,
    Field(max_length=CREDENTIAL_MAX_LENGTH),
    AfterValidator(validate_password),
]
Bio = Annotated[str, Field(max_length=500), AfterValidator(str.strip)]


class AccountForm(BaseModel):
    """Immutable strict base for browser account input."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        frozen=True,
        strict=True,
        extra="forbid",
    )


class SignupForm(AccountForm):
    """Validated account registration input."""

    username: Username
    password: StrongPassword


class LoginForm(AccountForm):
    """Normalized login input without policy rejection for existing passwords."""

    username: Username
    password: Password


class BioForm(AccountForm):
    """Bounded public biography input."""

    bio: Bio


class PasswordChangeForm(AccountForm):
    """Current credential plus a distinct strong replacement."""

    current_password: Password
    new_password: StrongPassword

    @model_validator(mode="after")
    def require_distinct_password(self) -> "PasswordChangeForm":
        """Reject reuse before the persistence boundary."""
        if self.current_password == self.new_password:
            raise PydanticCustomError(
                CREDENTIAL_REUSE_CODE,
                CREDENTIAL_REUSE_MESSAGE,
            )
        return self


class ProfilePath(AccountForm):
    """Validated public profile route input."""

    username: Username
