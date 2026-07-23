"""Minimal signed-session mutation helpers."""

import secrets
from typing import Final

from starlette.requests import Request

CSRF_TOKEN_BYTES: Final = 32


def clear_and_issue_session(
    request: Request,
    user_id: int,
    returned_session_version: int,
) -> str:
    """Replace all session state with identifiers and a fresh CSRF token."""
    csrf_token = secrets.token_urlsafe(CSRF_TOKEN_BYTES)
    request.session.clear()
    request.session["user_id"] = user_id
    request.session["session_version"] = returned_session_version
    request.session["csrf_token"] = csrf_token
    return csrf_token


def clear_session(request: Request) -> None:
    """Remove every signed-session value."""
    request.session.clear()
