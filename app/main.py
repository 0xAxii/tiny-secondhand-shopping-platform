"""FastAPI application wiring."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import Response
from starlette.staticfiles import StaticFiles

from app.features.accounts.router import router as accounts_router
from app.features.chat.router import router as chat_router
from app.features.ledger.router import router as ledger_router
from app.features.moderation.router import router as moderation_router
from app.features.products.router import router as products_router
from app.features.staff.router import router as staff_router
from app.security.headers import SecurityHeadersMiddleware
from app.settings import Settings
from app.templates import templates


def controlled_http_error(request: Request, error: Exception) -> Response:
    """Keep browser recovery navigable without exposing API error details."""
    if not isinstance(error, HTTPException):
        raise error
    if "text/html" not in request.headers.get("accept", ""):
        return JSONResponse(
            {"detail": "Request denied"},
            status_code=error.status_code,
            headers=error.headers,
        )
    return templates.TemplateResponse(
        request,
        "errors/http.html",
        {"status_code": error.status_code},
        status_code=error.status_code,
        headers=error.headers,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application from validated configuration."""
    configuration = settings if settings is not None else Settings()
    application = FastAPI(title="Tiny Secondhand Marketplace")
    application.add_middleware(
        SessionMiddleware,
        secret_key=configuration.secret_key.get_secret_value(),
        session_cookie=configuration.session_cookie_name,
        same_site="lax",
        https_only=configuration.session_https_only,
    )
    application.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=list(configuration.allowed_hosts),
    )
    application.add_middleware(SecurityHeadersMiddleware)
    application.add_exception_handler(HTTPException, controlled_http_error)
    application.mount(
        "/static",
        StaticFiles(directory=configuration.static_directory, check_dir=False),
        name="static",
    )
    for router in (
        accounts_router,
        products_router,
        chat_router,
        ledger_router,
        moderation_router,
        staff_router,
    ):
        application.include_router(router)
    return application


app = create_app()
