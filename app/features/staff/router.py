"""CSRF-protected custom staff routes."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError

from app.auth.dependencies import SessionDependency, active_user
from app.features.accounts.forms import csrf_token
from app.features.staff.ledger_pages import router as ledger_pages_router
from app.features.staff.pages import router as pages_router
from app.features.staff.schemas import StaffMutation
from app.features.staff.service import (
    delete_message,
    delete_product,
    delete_report,
    reset_login_throttles,
    set_product_blocked,
    set_user_active,
)
from app.models import User
from app.security.csrf import verify_csrf
from app.templates import templates
from app.types import MessageId, ProductId, ReportId, UserId


async def staff_user(
    user: Annotated[User, Depends(active_user)],
) -> User:
    """Require an active database-backed staff account."""
    if not user.is_staff:
        raise HTTPException(status.HTTP_403_FORBIDDEN)
    return user


StaffUser = Annotated[User, Depends(staff_user)]
router = APIRouter(
    prefix="/staff",
    dependencies=[Depends(staff_user)],
)
router.include_router(pages_router)
router.include_router(ledger_pages_router)


@router.get("")
@router.get("/")
async def dashboard() -> RedirectResponse:
    """Open the staff inventory at its user section."""
    return RedirectResponse("/staff/users", status.HTTP_307_TEMPORARY_REDIRECT)


async def mutation(
    request: Request,
    active_section: str,
) -> StaffMutation | HTMLResponse:
    """Parse a bounded reason after synchronized CSRF verification."""
    try:
        async with request.form() as form:
            return StaffMutation.model_validate({"reason": form.get("reason")})
    except ValidationError:
        return templates.TemplateResponse(
            request,
            "staff/invalid_reason.html",
            {
                "action": request.url.path,
                "active_section": active_section,
                "csrf_token": csrf_token(request),
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )


@router.post(
    "/users/{user_id}/activate",
    dependencies=[Depends(verify_csrf)],
)
async def activate_user(
    request: Request,
    user_id: int,
    actor: StaffUser,
    session: SessionDependency,
) -> Response:
    """Activate one nonstaff user."""
    command = await mutation(request, "users")
    if isinstance(command, HTMLResponse):
        return command
    await set_user_active(
        session,
        actor,
        UserId(user_id),
        active=True,
        command=command,
    )
    return RedirectResponse("/staff/users", status.HTTP_303_SEE_OTHER)


@router.post(
    "/users/{user_id}/deactivate",
    dependencies=[Depends(verify_csrf)],
)
async def deactivate_user(
    request: Request,
    user_id: int,
    actor: StaffUser,
    session: SessionDependency,
) -> Response:
    """Deactivate one nonstaff user."""
    command = await mutation(request, "users")
    if isinstance(command, HTMLResponse):
        return command
    await set_user_active(
        session,
        actor,
        UserId(user_id),
        active=False,
        command=command,
    )
    return RedirectResponse("/staff/users", status.HTTP_303_SEE_OTHER)


@router.post(
    "/products/{product_id}/block",
    dependencies=[Depends(verify_csrf)],
)
async def block_product(
    request: Request,
    product_id: int,
    actor: StaffUser,
    session: SessionDependency,
) -> Response:
    """Block one product."""
    command = await mutation(request, "products")
    if isinstance(command, HTMLResponse):
        return command
    await set_product_blocked(
        session,
        actor,
        ProductId(product_id),
        blocked=True,
        command=command,
    )
    return RedirectResponse("/staff/products", status.HTTP_303_SEE_OTHER)


@router.post(
    "/products/{product_id}/unblock",
    dependencies=[Depends(verify_csrf)],
)
async def unblock_product(
    request: Request,
    product_id: int,
    actor: StaffUser,
    session: SessionDependency,
) -> Response:
    """Unblock one product."""
    command = await mutation(request, "products")
    if isinstance(command, HTMLResponse):
        return command
    await set_product_blocked(
        session,
        actor,
        ProductId(product_id),
        blocked=False,
        command=command,
    )
    return RedirectResponse("/staff/products", status.HTTP_303_SEE_OTHER)


@router.post(
    "/products/{product_id}/delete",
    dependencies=[Depends(verify_csrf)],
)
async def remove_product(
    request: Request,
    product_id: int,
    actor: StaffUser,
    session: SessionDependency,
) -> Response:
    """Delete one product."""
    command = await mutation(request, "products")
    if isinstance(command, HTMLResponse):
        return command
    await delete_product(session, actor, ProductId(product_id), command)
    return RedirectResponse("/staff/products", status.HTTP_303_SEE_OTHER)


@router.post(
    "/messages/{message_id}/delete",
    dependencies=[Depends(verify_csrf)],
)
async def remove_message(
    request: Request,
    message_id: int,
    actor: StaffUser,
    session: SessionDependency,
) -> Response:
    """Delete one message."""
    command = await mutation(request, "messages")
    if isinstance(command, HTMLResponse):
        return command
    await delete_message(session, actor, MessageId(message_id), command)
    return RedirectResponse("/staff/messages", status.HTTP_303_SEE_OTHER)


@router.post(
    "/reports/{report_id}/delete",
    dependencies=[Depends(verify_csrf)],
)
async def remove_report(
    request: Request,
    report_id: int,
    actor: StaffUser,
    session: SessionDependency,
) -> Response:
    """Delete one report."""
    command = await mutation(request, "reports")
    if isinstance(command, HTMLResponse):
        return command
    await delete_report(session, actor, ReportId(report_id), command)
    return RedirectResponse("/staff/reports", status.HTTP_303_SEE_OTHER)


@router.post(
    "/login-throttles/reset",
    dependencies=[Depends(verify_csrf)],
)
async def reset_throttles(
    request: Request,
    actor: StaffUser,
    session: SessionDependency,
) -> Response:
    """Reset opaque login throttles."""
    command = await mutation(request, "login-throttles")
    if isinstance(command, HTMLResponse):
        return command
    await reset_login_throttles(session, actor, command)
    return RedirectResponse("/staff/login-throttles", status.HTTP_303_SEE_OTHER)
