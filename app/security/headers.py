"""Security headers applied to every HTTP response."""

from typing import Final, override

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

CSP_DIRECTIVES: Final = (
    "default-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
)
CSP: Final = "; ".join(CSP_DIRECTIVES)
SECURITY_HEADERS: Final = (
    (
        "Content-Security-Policy",
        CSP,
    ),
    ("X-Frame-Options", "DENY"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "strict-origin-when-cross-origin"),
    ("Permissions-Policy", "camera=(), geolocation=(), microphone=()"),
)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach the application's browser security policy."""

    @override
    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        """Apply headers after the downstream response is created."""
        response = await call_next(request)
        for name, value in SECURITY_HEADERS:
            response.headers[name] = value
        return response
