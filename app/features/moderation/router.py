"""CSRF-protected user and product reporting routes."""

from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse
from pydantic import ValidationError
from sqlalchemy import func, select

from app.auth.dependencies import SessionDependency, active_user
from app.features.accounts.forms import csrf_token
from app.features.moderation.schemas import ReportReason
from app.features.moderation.service import (
    AlreadyReported,
    ReportAccepted,
    ReportRejectedError,
    report_product,
    report_user,
)
from app.models import Product, User
from app.security.csrf import verify_csrf
from app.templates import templates
from app.types import ProductId

router = APIRouter()
ActiveReporter = Annotated[User, Depends(active_user)]
FORM_ERROR: Final = "신고 사유는 10자 이상 500자 이하로 입력해 주세요."
REJECTED_ERROR: Final = "이 대상을 신고할 수 없습니다."
DUPLICATE_ERROR: Final = "이미 신고한 대상입니다."


async def _reason(request: Request) -> ReportReason:
    async with request.form() as data:
        return ReportReason.model_validate({"reason": data.get("reason")})


def _render(
    request: Request,
    *,
    target_label: str,
    error: str | None = None,
    result: ReportAccepted | None = None,
    status_code: int = status.HTTP_200_OK,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "moderation/report.html",
        {
            "action": request.url.path,
            "csrf_token": csrf_token(request),
            "error": error,
            "result": result,
            "target_label": target_label,
        },
        status_code=status_code,
    )


async def _user_target(session: SessionDependency, username: str) -> User:
    target = await session.scalar(
        select(User).where(func.lower(User.username) == username.lower()),
    )
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return target


async def _product_target(
    session: SessionDependency,
    product_id: int,
) -> Product:
    target = await session.get(Product, ProductId(product_id))
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return target


@router.get("/users/{username}/report", response_class=HTMLResponse)
async def user_report_page(
    request: Request,
    username: str,
    _reporter: ActiveReporter,
    session: SessionDependency,
) -> HTMLResponse:
    """Render a user-specific report form."""
    target = await _user_target(session, username)
    return _render(
        request,
        target_label=target.username,
    )


@router.post(
    "/users/{username}/report",
    dependencies=[Depends(verify_csrf)],
    response_class=HTMLResponse,
)
async def submit_user_report(
    request: Request,
    username: str,
    reporter: ActiveReporter,
    session: SessionDependency,
) -> Response:
    """Submit one user report without exposing reporter identity."""
    target = await _user_target(session, username)
    target_label = target.username
    try:
        result = await report_user(
            session,
            reporter.id,
            target.id,
            await _reason(request),
        )
    except ValidationError:
        return _render(
            request,
            target_label=target_label,
            error=FORM_ERROR,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    except ReportRejectedError:
        await session.rollback()
        return _render(
            request,
            target_label=target_label,
            error=REJECTED_ERROR,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if isinstance(result, AlreadyReported):
        return _render(
            request,
            target_label=target_label,
            error=DUPLICATE_ERROR,
            status_code=status.HTTP_409_CONFLICT,
        )
    await session.commit()
    return _render(
        request,
        target_label=target_label,
        result=result,
    )


@router.get("/products/{product_id}/report", response_class=HTMLResponse)
async def product_report_page(
    request: Request,
    product_id: int,
    _reporter: ActiveReporter,
    session: SessionDependency,
) -> HTMLResponse:
    """Render a product-specific report form."""
    target = await _product_target(session, product_id)
    return _render(
        request,
        target_label=target.name,
    )


@router.post(
    "/products/{product_id}/report",
    dependencies=[Depends(verify_csrf)],
    response_class=HTMLResponse,
)
async def submit_product_report(
    request: Request,
    product_id: int,
    reporter: ActiveReporter,
    session: SessionDependency,
) -> Response:
    """Submit one product report without accepting a target type."""
    target = await _product_target(session, product_id)
    target_label = target.name
    try:
        result = await report_product(
            session,
            reporter.id,
            target.id,
            await _reason(request),
        )
    except ValidationError:
        return _render(
            request,
            target_label=target_label,
            error=FORM_ERROR,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    except ReportRejectedError:
        await session.rollback()
        return _render(
            request,
            target_label=target_label,
            error=REJECTED_ERROR,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if isinstance(result, AlreadyReported):
        return _render(
            request,
            target_label=target_label,
            error=DUPLICATE_ERROR,
            status_code=status.HTTP_409_CONFLICT,
        )
    await session.commit()
    return _render(
        request,
        target_label=target_label,
        result=result,
    )
