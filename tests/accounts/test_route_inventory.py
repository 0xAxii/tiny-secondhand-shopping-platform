from typing import Final

from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from app.features.accounts.auth_routes import router as auth_router
from app.features.accounts.profile_routes import router as profile_router
from app.security.csrf import verify_csrf

SAFE_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS"})


def _depends_on_csrf(dependant: Dependant) -> bool:
    return dependant.call is verify_csrf or any(
        _depends_on_csrf(child) for child in dependant.dependencies
    )


def test_account_route_and_csrf_inventory_is_complete() -> None:
    routes = [
        route
        for router in (auth_router, profile_router)
        for route in router.routes
        if isinstance(route, APIRoute)
    ]

    assert {(next(iter(route.methods or ())), route.path) for route in routes} == {
        ("GET", "/signup"),
        ("POST", "/signup"),
        ("GET", "/login"),
        ("POST", "/login"),
        ("POST", "/logout"),
        ("GET", "/users/{username}"),
        ("GET", "/mypage"),
        ("POST", "/mypage"),
        ("GET", "/mypage/password"),
        ("POST", "/mypage/password"),
    }
    assert all(
        _depends_on_csrf(route.dependant)
        for route in routes
        if route.methods is not None and route.methods - SAFE_METHODS
    )
