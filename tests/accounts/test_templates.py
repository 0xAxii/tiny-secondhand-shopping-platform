from pathlib import Path


def test_required_fields_show_invalid_style_only_after_user_interaction() -> None:
    css = Path("static/css/app.css").read_text(encoding="utf-8")

    assert "input:user-invalid" in css
    assert 'form:has([aria-invalid="true"]) input:invalid' in css


def test_password_inputs_expose_the_server_maximum() -> None:
    for path in (
        Path("templates/accounts/signup.html"),
        Path("templates/accounts/login.html"),
        Path("templates/accounts/password.html"),
    ):
        template = path.read_text(encoding="utf-8")
        assert 'maxlength="1024"' not in template
        assert 'maxlength="128"' in template
