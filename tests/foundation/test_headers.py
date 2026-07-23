from types import MappingProxyType
from typing import Final

from fastapi.testclient import TestClient

from tests.foundation.fixture_app import app

EXPECTED_HEADERS: Final = MappingProxyType(
    {
        "content-security-policy": (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'self'; "
            "form-action 'self'"
        ),
        "permissions-policy": "camera=(), geolocation=(), microphone=()",
        "referrer-policy": "strict-origin-when-cross-origin",
        "x-content-type-options": "nosniff",
        "x-frame-options": "DENY",
    },
)


def test_security_headers_cover_success_and_error_responses() -> None:
    with TestClient(app) as client:
        success = client.get("/form")
        forbidden = client.post("/mutate")

    for response in (success, forbidden):
        assert {
            name: response.headers[name] for name in EXPECTED_HEADERS
        } == EXPECTED_HEADERS
