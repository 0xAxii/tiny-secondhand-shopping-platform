"""Authenticated global and direct chat HTTP routes."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError

from app.auth.dependencies import SessionDependency, active_user
from app.features.accounts.forms import csrf_token
from app.features.chat.schemas import ChatForm, ChatPath
from app.features.chat.service import (
    ChatMessage,
    direct_messages,
    find_recipient,
    global_messages,
    send_message,
)
from app.models import User
from app.security.csrf import verify_csrf
from app.templates import templates

router = APIRouter()
ActiveUser = Annotated[User, Depends(active_user)]


def _chat_context(
    request: Request,
    messages: list[ChatMessage],
    recipient: User | None,
) -> dict[str, str | None | list[ChatMessage] | User]:
    return {
        "csrf_token": csrf_token(request),
        "messages": messages,
        "recipient": recipient,
        "error": None,
    }


def _chat_path(username: str) -> ChatPath:
    try:
        return ChatPath(username=username)
    except ValidationError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND) from error


async def _render_global(
    request: Request,
    session: SessionDependency,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "chat/index.html",
        _chat_context(request, await global_messages(session), None),
    )


@router.get("/chat/", response_class=HTMLResponse)
@router.get("/chat/global", response_class=HTMLResponse)
async def chat_page(
    request: Request,
    _user: ActiveUser,
    session: SessionDependency,
) -> HTMLResponse:
    """Render the authenticated global chat page."""
    return await _render_global(request, session)


@router.get("/chat/global/messages", response_class=HTMLResponse)
async def global_fragment(
    request: Request,
    _user: ActiveUser,
    session: SessionDependency,
) -> HTMLResponse:
    """Render the escaped global message fragment used by polling."""
    return templates.TemplateResponse(
        request,
        "chat/messages.html",
        {"messages": await global_messages(session)},
    )


@router.post(
    "/chat/global/messages",
    dependencies=[Depends(verify_csrf)],
)
async def post_global(
    request: Request,
    user: ActiveUser,
    session: SessionDependency,
) -> Response:
    """Validate, CSRF-check, and persist one global message."""
    try:
        async with request.form() as data:
            form = ChatForm.model_validate({"content": data.get("content")})
    except ValidationError:
        response = await _render_global(request, session)
        response.status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
        return response
    _ = await send_message(session, user, form.content)
    return RedirectResponse("/chat/", status.HTTP_303_SEE_OTHER)


async def _render_direct(
    request: Request,
    session: SessionDependency,
    user: User,
    username: str,
) -> HTMLResponse:
    """Render an authorized direct conversation page."""
    path = _chat_path(username)
    recipient = await find_recipient(session, path.username)
    if recipient.id == user.id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, detail="Cannot message yourself"
        )
    return templates.TemplateResponse(
        request,
        "chat/direct.html",
        _chat_context(
            request, await direct_messages(session, user.id, recipient.id), recipient
        ),
    )


@router.get("/chat/with/{username}", response_class=HTMLResponse)
@router.get("/chat/users/{username}", response_class=HTMLResponse)
async def direct_page(
    request: Request,
    username: str,
    user: ActiveUser,
    session: SessionDependency,
) -> HTMLResponse:
    """Render an authorized direct message fragment."""
    return await _render_direct(request, session, user, username)


async def _direct_fragment(
    request: Request,
    username: str,
    user: User,
    session: SessionDependency,
) -> HTMLResponse:
    """Validate, CSRF-check, and persist one direct message."""
    path = _chat_path(username)
    recipient = await find_recipient(session, path.username)
    if recipient.id == user.id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, detail="Cannot message yourself"
        )
    messages = await direct_messages(session, user.id, recipient.id)
    if not messages:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return templates.TemplateResponse(
        request,
        "chat/messages.html",
        {"messages": messages},
    )


@router.get("/chat/with/{username}/messages", response_class=HTMLResponse)
@router.get("/chat/users/{username}/messages", response_class=HTMLResponse)
async def direct_fragment(
    request: Request,
    username: str,
    user: ActiveUser,
    session: SessionDependency,
) -> HTMLResponse:
    """Render an authorized direct message fragment."""
    return await _direct_fragment(request, username, user, session)


@router.post(
    "/chat/with/{username}/messages",
    dependencies=[Depends(verify_csrf)],
)
@router.post(
    "/chat/users/{username}/messages",
    dependencies=[Depends(verify_csrf)],
)
async def post_direct(
    request: Request,
    username: str,
    user: ActiveUser,
    session: SessionDependency,
) -> Response:
    """Validate, CSRF-check, and persist one direct message."""
    path = _chat_path(username)
    recipient = await find_recipient(session, path.username)
    try:
        async with request.form() as data:
            form = ChatForm.model_validate({"content": data.get("content")})
    except ValidationError:
        response = await _render_direct(request, session, user, username)
        response.status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
        return response
    _ = await send_message(session, user, form.content, recipient)
    return RedirectResponse(
        f"/chat/with/{recipient.username}", status.HTTP_303_SEE_OTHER
    )
