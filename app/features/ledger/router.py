"""Authenticated point-transfer and participant-history routes."""

from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ConfigDict, TypeAdapter, ValidationError

from app.auth.dependencies import SessionDependency, active_user
from app.features.accounts.forms import csrf_token
from app.features.ledger.schemas import TransferCommand
from app.features.ledger.service import (
    TransferRejectedError,
    history_for,
    transfer_points,
)
from app.models import User
from app.security.csrf import verify_csrf
from app.templates import templates

FORM_ERROR: Final = "입력값을 다시 확인해 주세요."
TRANSFER_ERROR: Final = "이체할 수 없습니다. 잔액과 받는 사람을 확인해 주세요."
TEXT_ADAPTER: Final[TypeAdapter[str]] = TypeAdapter(
    str,
    config=ConfigDict(strict=True),
)

router = APIRouter(prefix="/ledger")


async def ledger_user(
    request: Request,
    session: SessionDependency,
) -> User:
    """Require an active user and classify stale signed state as forbidden."""
    had_identity = "user_id" in request.session
    try:
        return await active_user(request, session)
    except HTTPException as error:
        if had_identity and error.status_code == status.HTTP_401_UNAUTHORIZED:
            raise HTTPException(status.HTTP_403_FORBIDDEN) from error
        raise


ActiveLedgerUser = Annotated[User, Depends(ledger_user)]


async def parse_transfer(request: Request) -> TransferCommand:
    """Parse exact integer form syntax into a strict transfer command."""
    async with request.form() as data:
        recipient = TEXT_ADAPTER.validate_python(data.get("recipient_username"))
        raw_amount = TEXT_ADAPTER.validate_python(data.get("amount"))
        memo = TEXT_ADAPTER.validate_python(data.get("memo"))
    amount = (
        int(raw_amount)
        if raw_amount.isascii() and raw_amount.isdecimal()
        else raw_amount
    )
    return TransferCommand.model_validate(
        {
            "recipient_username": recipient,
            "amount": amount,
            "memo": memo,
        },
    )


def form_context(request: Request, error: str | None) -> dict[str, str | int | None]:
    """Build the transfer-form rendering context."""
    return {
        "csrf_token": csrf_token(request),
        "error": error,
    }


@router.get("/new", response_class=HTMLResponse)
async def new_transfer(
    request: Request,
    user: ActiveLedgerUser,
) -> HTMLResponse:
    """Render the point-transfer form."""
    return templates.TemplateResponse(
        request,
        "ledger/new.html",
        {**form_context(request, None), "balance": user.balance},
    )


@router.post(
    "",
    dependencies=[Depends(verify_csrf)],
    response_class=HTMLResponse,
)
async def create_transfer(
    request: Request,
    user: ActiveLedgerUser,
    session: SessionDependency,
) -> Response:
    """Validate and atomically persist one non-cash point transfer."""
    current_balance = user.balance
    try:
        command = await parse_transfer(request)
    except ValidationError:
        return templates.TemplateResponse(
            request,
            "ledger/new.html",
            {**form_context(request, FORM_ERROR), "balance": current_balance},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    try:
        await transfer_points(session, user.id, command)
        await session.commit()
    except TransferRejectedError:
        await session.rollback()
        return templates.TemplateResponse(
            request,
            "ledger/new.html",
            {**form_context(request, TRANSFER_ERROR), "balance": current_balance},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return RedirectResponse("/ledger?sent=1", status.HTTP_303_SEE_OTHER)


@router.get("", response_class=HTMLResponse)
async def history(
    request: Request,
    user: ActiveLedgerUser,
    session: SessionDependency,
) -> HTMLResponse:
    """Render the current participant's immutable history."""
    return templates.TemplateResponse(
        request,
        "ledger/history.html",
        {
            "transfers": await history_for(session, user.id),
            "sent": request.query_params.get("sent") == "1",
        },
    )
