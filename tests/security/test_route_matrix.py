from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Final

import pytest
from fastapi import HTTPException
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, APIRouter

from app.auth.dependencies import active_user
from app.features.accounts.auth_routes import router as account_auth_router
from app.features.accounts.profile_routes import router as account_profile_router
from app.features.chat.router import router as chat_router
from app.features.ledger.router import ledger_user
from app.features.ledger.router import router as ledger_router
from app.features.moderation.router import router as moderation_router
from app.features.products.router import router as products_router
from app.features.staff.ledger_pages import router as staff_ledger_router
from app.features.staff.pages import router as staff_pages_router
from app.features.staff.router import router as staff_router
from app.features.staff.router import staff_user
from app.main import app
from app.models import User
from app.security.csrf import verify_csrf

ROUTERS: Final[tuple[tuple[str, APIRouter], ...]] = (
    ("", account_auth_router),
    ("", account_profile_router),
    ("", products_router),
    ("", chat_router),
    ("", ledger_router),
    ("", moderation_router),
    ("", staff_router),
    ("/staff", staff_pages_router),
    ("/staff", staff_ledger_router),
)


def _depends_on(
    dependant: Dependant,
    dependency: Callable[..., Awaitable[User | None]]
    | Callable[..., AsyncIterator[None]],
) -> bool:
    return dependant.call is dependency or any(
        _depends_on(child, dependency) for child in dependant.dependencies
    )


def _routes() -> list[tuple[str, APIRoute]]:
    return [
        (f"{prefix}{route.path}", route)
        for prefix, router in ROUTERS
        for route in router.routes
        if isinstance(route, APIRoute)
    ]


def test_assignment_route_inventory_and_mutation_security_matrix() -> None:
    assert app.title
    routes = _routes()
    paths = {path for path, _route in routes}

    assert {
        "/signup",
        "/login",
        "/logout",
        "/users/{username}",
        "/mypage",
        "/mypage/password",
        "/products/",
        "/products/new",
        "/products/mine",
        "/products/{product_id}",
        "/products/{product_id}/edit",
        "/products/{product_id}/delete",
        "/chat/global",
        "/chat/global/messages",
        "/chat/users/{username}",
        "/chat/users/{username}/messages",
        "/ledger/new",
        "/ledger",
        "/users/{username}/report",
        "/products/{product_id}/report",
        "/staff/users",
        "/staff/products",
        "/staff/messages",
        "/staff/reports",
        "/staff/transfers",
        "/staff/login-throttles",
        "/staff/audits",
    } <= paths

    mutations = [
        route
        for _path, route in routes
        if route.methods is not None and route.methods - {"GET", "HEAD", "OPTIONS"}
    ]
    assert mutations
    assert all(_depends_on(route.dependant, verify_csrf) for route in mutations)
    staff_mutations = [
        route
        for path, route in routes
        if path.startswith("/staff/")
        and route.methods is not None
        and route.methods - {"GET", "HEAD", "OPTIONS"}
    ]
    assert staff_mutations
    assert all(_depends_on(route.dependant, staff_user) for route in staff_mutations)
    assert all(_depends_on(route.dependant, verify_csrf) for route in staff_mutations)
    protected_mutations = {
        route.path
        for route in mutations
        if _depends_on(route.dependant, active_user)
        or _depends_on(route.dependant, ledger_user)
    }
    assert {
        "/logout",
        "/mypage",
        "/mypage/password",
        "/products/new",
        "/products/{product_id}/edit",
        "/products/{product_id}/delete",
        "/chat/global/messages",
        "/chat/users/{username}/messages",
        "/ledger",
        "/users/{username}/report",
        "/products/{product_id}/report",
    } - {"/logout"} <= protected_mutations


@pytest.mark.anyio
async def test_staff_user_rejects_nonstaff_user() -> None:
    user = User(username="member", password_hash="unused", is_staff=False)

    with pytest.raises(HTTPException) as denied:
        _ = await staff_user(user)

    assert denied.value.status_code == 403
