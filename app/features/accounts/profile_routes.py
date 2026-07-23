"""Public and authenticated profile routes."""

from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pwdlib import PasswordHash
from pydantic import ValidationError
from sqlalchemy import func, select

from app.auth.dependencies import (
    SessionDependency,
    active_user,
    bump_session_version,
)
from app.features.accounts.forms import (
    csrf_token,
    parse_bio,
    parse_password_change,
)
from app.features.accounts.schemas import ProfilePath
from app.models import User
from app.security.csrf import verify_csrf
from app.security.sessions import clear_and_issue_session
from app.templates import templates

FORM_ERROR: Final = "입력값을 다시 확인해 주세요."
CURRENT_CREDENTIAL_ERROR: Final = "현재 비밀번호를 확인해 주세요."

router = APIRouter()
ActiveUserDependency = Annotated[User, Depends(active_user)]


@router.get("/users/{username}", response_class=HTMLResponse)
async def public_profile(
    request: Request,
    username: str,
    session: SessionDependency,
) -> HTMLResponse:
    """Render only the public username and biography."""
    try:
        path = ProfilePath(username=username)
    except ValidationError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND) from error
    user = await session.scalar(
        select(User).where(
            func.lower(User.username) == path.username,
            User.is_active.is_(True),
        ),
    )
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return templates.TemplateResponse(
        request,
        "accounts/public_profile.html",
        {"profile_username": user.username, "profile_bio": user.bio},
    )


@router.get("/mypage", response_class=HTMLResponse)
async def mypage(
    request: Request,
    user: ActiveUserDependency,
) -> HTMLResponse:
    """Render the authenticated account editor."""
    return templates.TemplateResponse(
        request,
        "accounts/mypage.html",
        {
            "csrf_token": csrf_token(request),
            "username": user.username,
            "bio": user.bio,
            "error": None,
            "saved": request.query_params.get("saved") == "1",
        },
    )


@router.post(
    "/mypage",
    dependencies=[Depends(verify_csrf)],
    response_class=HTMLResponse,
)
async def update_mypage(
    request: Request,
    user: ActiveUserDependency,
    session: SessionDependency,
) -> Response:
    """Validate and persist the current user's public biography."""
    try:
        form = await parse_bio(request)
    except ValidationError:
        return templates.TemplateResponse(
            request,
            "accounts/mypage.html",
            {
                "csrf_token": csrf_token(request),
                "username": user.username,
                "bio": user.bio,
                "error": FORM_ERROR,
                "saved": False,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    user.bio = form.bio
    await session.commit()
    return RedirectResponse("/mypage?saved=1", status.HTTP_303_SEE_OTHER)


@router.get("/mypage/password", response_class=HTMLResponse)
async def password_page(
    request: Request,
    _user: ActiveUserDependency,
) -> HTMLResponse:
    """Render the protected password-change form."""
    return templates.TemplateResponse(
        request,
        "accounts/password.html",
        {"csrf_token": csrf_token(request), "error": None},
    )


@router.post(
    "/mypage/password",
    dependencies=[Depends(verify_csrf)],
    response_class=HTMLResponse,
)
async def change_password(
    request: Request,
    user: ActiveUserDependency,
    session: SessionDependency,
) -> Response:
    """Replace the hash, rotate the version, and preserve this browser."""
    try:
        form = await parse_password_change(request)
    except ValidationError:
        return templates.TemplateResponse(
            request,
            "accounts/password.html",
            {"csrf_token": csrf_token(request), "error": FORM_ERROR},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if not PasswordHash.recommended().verify(
        form.current_password,
        user.password_hash,
    ):
        return templates.TemplateResponse(
            request,
            "accounts/password.html",
            {"csrf_token": csrf_token(request), "error": CURRENT_CREDENTIAL_ERROR},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    user.password_hash = PasswordHash.recommended().hash(form.new_password)
    version = await bump_session_version(session, user.id)
    await session.commit()
    _ = clear_and_issue_session(request, user.id, version)
    return RedirectResponse("/mypage?password_changed=1", status.HTTP_303_SEE_OTHER)
