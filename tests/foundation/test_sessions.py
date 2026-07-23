from base64 import b64decode

from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner
from pydantic import TypeAdapter

from tests.foundation.fixture_app import app, settings


def test_signed_session_contains_only_minimal_keys() -> None:
    with TestClient(app) as client:
        response = client.get("/form")

        cookie = client.cookies.get(settings.session_cookie_name)
        assert response.status_code == 200
        assert cookie is not None
        unsigned = TimestampSigner(
            settings.secret_key.get_secret_value(),
        ).unsign(cookie)
        payload = TypeAdapter(dict[str, str | int]).validate_json(
            b64decode(unsigned),
        )
        assert set(payload) == {"user_id", "session_version", "csrf_token"}
        assert payload["user_id"] == 7
        assert payload["session_version"] == 3


def test_session_cookie_uses_required_browser_flags() -> None:
    with TestClient(app) as client:
        response = client.get("/form")

    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "secure" not in cookie


def test_logout_clears_the_signed_session() -> None:
    with TestClient(app) as client:
        form = client.get("/form")
        token = form.headers["x-test-csrf-token"]

        response = client.post("/logout", headers={"X-CSRF-Token": token})

        assert response.status_code == 204
        assert "expires=thu, 01 jan 1970" in response.headers["set-cookie"].lower()
