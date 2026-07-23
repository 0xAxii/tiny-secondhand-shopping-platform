from typing import Final

from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from app.main import app as production_app
from app.security.csrf import verify_csrf
from app.templates import templates
from tests.foundation.fixture_app import app as fixture_app

SAFE_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS"})


def _depends_on_csrf(dependant: Dependant) -> bool:
    return dependant.call is verify_csrf or any(
        _depends_on_csrf(child) for child in dependant.dependencies
    )


def test_every_mutating_production_route_requires_csrf() -> None:
    mutating = [
        route
        for route in production_app.routes
        if isinstance(route, APIRoute)
        and route.methods is not None
        and route.methods - SAFE_METHODS
    ]

    assert all(_depends_on_csrf(route.dependant) for route in mutating)


def test_fixture_inventory_includes_login_and_requires_csrf() -> None:
    mutating = [
        route
        for route in fixture_app.routes
        if isinstance(route, APIRoute)
        and route.methods is not None
        and route.methods - {"GET", "HEAD", "OPTIONS"}
    ]

    assert {route.path for route in mutating} == {"/login", "/logout", "/mutate"}
    assert all(_depends_on_csrf(route.dependant) for route in mutating)


def test_main_has_no_test_probe_routes() -> None:
    paths = {
        route.path for route in production_app.routes if isinstance(route, APIRoute)
    }
    assert "/form" not in paths
    assert "/mutate" not in paths
    assert production_app.title


def test_jinja_environment_enables_html_autoescape() -> None:
    autoescape = templates.env.autoescape
    assert callable(autoescape)
    assert autoescape("page.html") is True
    assert autoescape("notes.txt") is False
