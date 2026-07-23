"""Environment-driven initial staff account bootstrap."""

import os
from typing import ClassVar

import anyio
from pwdlib import PasswordHash
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.db import SESSION_FACTORY
from app.features.accounts.schemas import SignupForm, Username
from app.models import User


class StaffBootstrapSettings(BaseModel):
    """Validated STAFF_USERNAME and STAFF_PASSWORD input."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="ignore",
        frozen=True,
        strict=True,
    )

    username: Username
    password: SecretStr

    @classmethod
    def from_environment(cls) -> "StaffBootstrapSettings":
        """Parse only the two named bootstrap variables."""
        return cls.model_validate(
            {
                "username": os.getenv("STAFF_USERNAME"),
                "password": os.getenv("STAFF_PASSWORD"),
            },
        )


async def bootstrap(configuration: StaffBootstrapSettings) -> int:
    """Create one new active staff user without overwriting existing data."""
    try:
        form = SignupForm(
            username=configuration.username,
            password=configuration.password.get_secret_value(),
        )
    except ValidationError:
        return 2
    async with SESSION_FACTORY() as session:
        existing = await session.scalar(
            select(User.id).where(func.lower(User.username) == form.username),
        )
        if existing is not None:
            return 3
        session.add(
            User(
                username=form.username,
                password_hash=PasswordHash.recommended().hash(form.password),
                is_staff=True,
                is_active=True,
            ),
        )
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            return 3
    return 0


def main() -> None:
    """Exit silently with a stable status and never print credentials."""
    try:
        configuration = StaffBootstrapSettings.from_environment()
    except ValidationError:
        raise SystemExit(2) from None
    raise SystemExit(anyio.run(bootstrap, configuration))


if __name__ == "__main__":
    main()
