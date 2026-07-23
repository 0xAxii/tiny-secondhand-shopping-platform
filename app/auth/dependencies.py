"""Database-backed current-user authorization dependencies."""

from typing import Annotated, ClassVar, NoReturn

from fastapi import Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import User
from app.security.sessions import clear_session
from app.types import UserId

SessionDependency = Annotated[AsyncSession, Depends(get_session)]


class SessionIdentity(BaseModel):
    """Strict signed identifiers accepted from a browser session."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        frozen=True,
        strict=True,
        extra="ignore",
    )

    user_id: UserId
    session_version: Annotated[int, Field(ge=0)]


def deny(request: Request, status_code: int) -> NoReturn:
    """Clear invalid signed state before returning a generic denial."""
    clear_session(request)
    raise HTTPException(status_code=status_code, detail="Authentication required")


async def current_user(
    request: Request,
    session: SessionDependency,
) -> User:
    """Load and verify the signed user identity on every request."""
    try:
        identity = SessionIdentity.model_validate(request.session)
    except ValidationError:
        deny(request, status.HTTP_401_UNAUTHORIZED)
    user = await session.get(User, identity.user_id)
    if user is None or user.session_version != identity.session_version:
        deny(request, status.HTTP_401_UNAUTHORIZED)
    request.state.is_staff = user.is_staff
    return user


async def active_user(
    request: Request,
    session: SessionDependency,
) -> User:
    """Require the current database row to remain active."""
    user = await current_user(request, session)
    if not user.is_active:
        deny(request, status.HTTP_403_FORBIDDEN)
    return user


async def bump_session_version(
    session: AsyncSession,
    user_id: UserId,
) -> int:
    """Atomically increment and return one user's session version."""
    result = await session.execute(
        update(User)
        .where(User.id == user_id)
        .values(session_version=User.session_version + 1)
        .returning(User.session_version),
    )
    return result.scalar_one()
