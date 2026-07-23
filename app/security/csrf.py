"""Synchronized-token CSRF verification."""

from __future__ import annotations

import secrets
from typing import TYPE_CHECKING, Final

from fastapi import HTTPException, Request, status
from pydantic import ConfigDict, TypeAdapter, ValidationError

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from starlette.datastructures import FormData

CSRF_ERROR: Final = "CSRF validation failed"
TEXT_ADAPTER: Final[TypeAdapter[str]] = TypeAdapter(
    str,
    config=ConfigDict(strict=True),
)


async def verify_csrf(request: Request) -> AsyncIterator[None]:
    """Require a constant-time match with the token stored in the session."""
    form: FormData | None = None
    try:
        try:
            stored_token = TEXT_ADAPTER.validate_python(
                request.session.get("csrf_token"),
            )
            header_token = request.headers.get("X-CSRF-Token")
            if header_token is None:
                form = await request.form()
                candidate = TEXT_ADAPTER.validate_python(
                    form.get("csrf_token"),
                )
            else:
                candidate = header_token
        except ValidationError as error:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=CSRF_ERROR,
            ) from error
        if not secrets.compare_digest(stored_token, candidate):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=CSRF_ERROR,
            )
        yield
    finally:
        if form is not None:
            await form.close()
