"""Registration and session routes."""

from datetime import UTC, datetime
from typing import Final

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError

from app.auth.dependencies import SessionDependency, bump_session_version
from app.features.accounts.forms import csrf_token, parse_login, parse_signup
from app.features.accounts.service import (
    GENERIC_LOGIN_ERROR,
    LoginDeniedError,
    UsernameUnavailableError,
    authenticate,
    create_user,
)
from app.security.csrf import verify_csrf
from app.security.sessions import clear_and_issue_session, clear_session
from app.templates import templates

FORM_ERROR: Final = "입력값을 다시 확인해 주세요."
USERNAME_INPUT_ERROR: Final = "아이디 형식을 확인해 주세요."
USERNAME_UNAVAILABLE_ERROR: Final = "이미 사용할 수 없는 아이디입니다."
CREDENTIAL_POLICY_ERROR: Final = "비밀번호 정책을 확인해 주세요."

router = APIRouter()


@router.get("/signup", response_class=HTMLResponse)
async def signup_page(request: Request) -> HTMLResponse:
    """Render the registration form."""
    return templates.TemplateResponse(
        request,
        "accounts/signup.html",
        {
            "csrf_token": csrf_token(request),
            "error": None,
            "username_error": None,
            "password_error": None,
        },
    )


@router.post(
    "/signup",
    dependencies=[Depends(verify_csrf)],
    response_class=HTMLResponse,
)
async def signup(request: Request, session: SessionDependency) -> Response:
    """Create a normalized account with a password hash."""
    try:
        form = await parse_signup(request)
        _ = await create_user(session, form)
        await session.commit()
    except ValidationError as error:
        locations = {item["loc"] for item in error.errors()}
        return templates.TemplateResponse(
            request,
            "accounts/signup.html",
            {
                "csrf_token": csrf_token(request),
                "error": FORM_ERROR,
                "username_error": (
                    USERNAME_INPUT_ERROR if ("username",) in locations else None
                ),
                "password_error": (
                    CREDENTIAL_POLICY_ERROR if ("password",) in locations else None
                ),
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    except UsernameUnavailableError:
        return templates.TemplateResponse(
            request,
            "accounts/signup.html",
            {
                "csrf_token": csrf_token(request),
                "error": FORM_ERROR,
                "username_error": USERNAME_UNAVAILABLE_ERROR,
                "password_error": None,
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    return RedirectResponse("/login?registered=1", status.HTTP_303_SEE_OTHER)


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request) -> HTMLResponse:
    """Render the generic login form."""
    return templates.TemplateResponse(
        request,
        "accounts/login.html",
        {
            "csrf_token": csrf_token(request),
            "error": None,
            "registered": request.query_params.get("registered") == "1",
        },
    )


@router.post(
    "/login",
    dependencies=[Depends(verify_csrf)],
    response_class=HTMLResponse,
)
async def login(request: Request, session: SessionDependency) -> Response:
    """Authenticate, commit a new session version, then rotate the cookie."""
    peer_host = request.client.host if request.client is not None else ""
    try:
        form = await parse_login(request)
        user = await authenticate(session, form, peer_host, datetime.now(UTC))
    except (ValidationError, LoginDeniedError):
        await session.commit()
        return templates.TemplateResponse(
            request,
            "accounts/login.html",
            {
                "csrf_token": csrf_token(request),
                "error": GENERIC_LOGIN_ERROR,
                "registered": False,
            },
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    version = await bump_session_version(session, user.id)
    await session.commit()
    _ = clear_and_issue_session(request, user.id, version)
    return RedirectResponse("/mypage", status.HTTP_303_SEE_OTHER)


@router.post("/logout", dependencies=[Depends(verify_csrf)])
async def logout(request: Request) -> RedirectResponse:
    """Clear all signed browser state."""
    clear_session(request)
    return RedirectResponse("/login", status.HTTP_303_SEE_OTHER)
