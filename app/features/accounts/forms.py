"""Typed extraction of browser form fields."""

import secrets
from typing import Final

from fastapi import Request

from app.features.accounts.schemas import (
    BioForm,
    LoginForm,
    PasswordChangeForm,
    SignupForm,
)

CSRF_TOKEN_BYTES: Final = 32


def csrf_token(request: Request) -> str:
    """Return existing CSRF state or create an anonymous form token."""
    token = request.session.get("csrf_token")
    if isinstance(token, str):
        return token
    token = secrets.token_urlsafe(CSRF_TOKEN_BYTES)
    request.session.clear()
    request.session["csrf_token"] = token
    return token


async def parse_signup(request: Request) -> SignupForm:
    """Parse a registration form at the HTTP boundary."""
    async with request.form() as data:
        return SignupForm.model_validate(
            {"username": data.get("username"), "password": data.get("password")},
        )


async def parse_login(request: Request) -> LoginForm:
    """Parse a login form at the HTTP boundary."""
    async with request.form() as data:
        return LoginForm.model_validate(
            {"username": data.get("username"), "password": data.get("password")},
        )


async def parse_bio(request: Request) -> BioForm:
    """Parse a biography form at the HTTP boundary."""
    async with request.form() as data:
        return BioForm.model_validate({"bio": data.get("bio")})


async def parse_password_change(request: Request) -> PasswordChangeForm:
    """Parse a password-change form at the HTTP boundary."""
    async with request.form() as data:
        return PasswordChangeForm.model_validate(
            {
                "current_password": data.get("current_password"),
                "new_password": data.get("new_password"),
            },
        )
