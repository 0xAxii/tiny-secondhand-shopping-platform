from html import escape

from fastapi import Depends, FastAPI, Request, Response, status
from fastapi.responses import HTMLResponse, PlainTextResponse
from starlette.middleware.sessions import SessionMiddleware

from app.security.csrf import verify_csrf
from app.security.headers import SecurityHeadersMiddleware
from app.security.sessions import clear_and_issue_session, clear_session
from app.settings import Settings

settings = Settings()


def create_fixture_app() -> FastAPI:
    fixture = FastAPI(title="Foundation QA fixture")
    mutation_count = 0
    fixture.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key.get_secret_value(),
        session_cookie=settings.session_cookie_name,
        same_site="lax",
        https_only=settings.session_https_only,
    )
    fixture.add_middleware(SecurityHeadersMiddleware)

    async def form(request: Request) -> HTMLResponse:
        request.session["stale_role"] = "admin"
        token = clear_and_issue_session(
            request,
            user_id=7,
            returned_session_version=3,
        )
        body = (
            '<form method="post" action="/mutate">'
            f'<input type="hidden" name="csrf_token" value="{escape(token)}">'
            "</form>"
        )
        return HTMLResponse(body, headers={"X-Test-CSRF-Token": token})

    async def mutate() -> Response:
        nonlocal mutation_count
        mutation_count += 1
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    async def login() -> Response:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    async def logout(request: Request) -> Response:
        clear_session(request)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    async def state() -> PlainTextResponse:
        return PlainTextResponse(str(mutation_count))

    fixture.add_api_route(
        "/form",
        form,
        methods=["GET"],
        response_class=HTMLResponse,
    )
    for path, endpoint in (
        ("/mutate", mutate),
        ("/login", login),
        ("/logout", logout),
    ):
        fixture.add_api_route(
            path,
            endpoint,
            methods=["POST"],
            dependencies=[Depends(verify_csrf)],
            status_code=status.HTTP_204_NO_CONTENT,
        )
    fixture.add_api_route(
        "/state",
        state,
        methods=["GET"],
        response_class=PlainTextResponse,
    )
    return fixture


app = create_fixture_app()
