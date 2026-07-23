from base64 import urlsafe_b64decode

from fastapi.testclient import TestClient

from tests.foundation.fixture_app import create_fixture_app, settings


def _decode_urlsafe(segment: str) -> bytes:
    return urlsafe_b64decode(f"{segment}{'=' * (-len(segment) % 4)}")


def _tamper_signed_cookie(cookie: str) -> str:
    prefix, separator, signature = cookie.rpartition(".")
    assert separator
    assert signature
    replacement = "A" if signature[0] != "A" else "B"
    tampered_signature = f"{replacement}{signature[1:]}"
    assert _decode_urlsafe(signature) != _decode_urlsafe(tampered_signature)
    return f"{prefix}.{tampered_signature}"


def test_cookie_tampering_changes_decoded_signature_bytes() -> None:
    signature = "A" * 27
    tampered = _tamper_signed_cookie(f"payload.timestamp.{signature}")
    tampered_signature = tampered.rpartition(".")[2]

    assert _decode_urlsafe(signature) != _decode_urlsafe(tampered_signature)


def test_valid_form_token_permits_mutation() -> None:
    app = create_fixture_app()
    with TestClient(app) as client:
        form = client.get("/form")
        token = form.headers["x-test-csrf-token"]

        response = client.post("/mutate", data={"csrf_token": token})

        assert response.status_code == 204
        assert client.get("/state").text == "1"


def test_valid_header_token_permits_mutation() -> None:
    app = create_fixture_app()
    with TestClient(app) as client:
        token = client.get("/form").headers["x-test-csrf-token"]

        response = client.post("/mutate", headers={"X-CSRF-Token": token})

        assert response.status_code == 204


def test_missing_wrong_and_malformed_tokens_are_rejected() -> None:
    app = create_fixture_app()
    with TestClient(app) as client:
        _ = client.get("/form")

        missing = client.post("/mutate")
        wrong = client.post("/mutate", data={"csrf_token": "wrong"})
        malformed = client.post(
            "/mutate",
            files={"csrf_token": ("token.txt", b"not-a-field")},
        )

        assert [missing.status_code, wrong.status_code, malformed.status_code] == [
            403,
            403,
            403,
        ]
        assert client.get("/state").text == "0"


def test_tampered_cookie_is_anonymous_and_cannot_mutate() -> None:
    app = create_fixture_app()
    with TestClient(app) as client:
        form = client.get("/form")
        token = form.headers["x-test-csrf-token"]
        cookie_name = settings.session_cookie_name
        cookie = client.cookies.get(cookie_name)
        assert cookie is not None
        tampered = _tamper_signed_cookie(cookie)

        response = client.post(
            "/mutate",
            headers={
                "Cookie": f"{cookie_name}={tampered}",
                "X-CSRF-Token": token,
            },
        )

        assert response.status_code == 403
        assert client.get("/state").text == "0"
