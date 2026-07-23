import pytest
from pydantic import ValidationError

from app.features.accounts.schemas import (
    BioForm,
    LoginForm,
    PasswordChangeForm,
    SignupForm,
)


def test_signup_normalizes_username_and_accepts_documented_password() -> None:
    form = SignupForm(username="  Alice_7  ", password="pw-Alice-2026!")

    assert form.username == "alice_7"
    assert form.password == "pw-Alice-2026!"


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("ab", "pw-Alice-2026!"),
        ("alice!", "pw-Alice-2026!"),
        ("alice", "short!A1"),
        ("alice", "all-lowercase-2026!"),
        ("alice", "NOLOWERCASE-2026!"),
        ("alice", "NoNumberHere!!"),
        ("alice", "NoSymbol2026"),
    ],
)
def test_signup_rejects_malformed_username_and_weak_password(
    username: str,
    password: str,
) -> None:
    with pytest.raises(ValidationError):
        _ = SignupForm(username=username, password=password)


def test_bio_is_trimmed_and_bounded() -> None:
    assert BioForm(bio="  안녕하세요  ").bio == "안녕하세요"
    with pytest.raises(ValidationError):
        _ = BioForm(bio="x" * 501)


def test_password_change_rejects_reusing_current_password() -> None:
    with pytest.raises(ValidationError):
        _ = PasswordChangeForm(
            current_password="pw-Alice-2026!",
            new_password="pw-Alice-2026!",
        )


@pytest.mark.parametrize("length", [129, 200_003])
def test_every_password_boundary_rejects_oversized_input(length: int) -> None:
    oversized = "Aa1!" + ("x" * (length - 4))

    with pytest.raises(ValidationError):
        _ = SignupForm(username="alice", password=oversized)
    with pytest.raises(ValidationError):
        _ = LoginForm(username="alice", password=oversized)
    with pytest.raises(ValidationError):
        _ = PasswordChangeForm(
            current_password=oversized,
            new_password="pw-Alice-New-2026!",
        )
    with pytest.raises(ValidationError):
        _ = PasswordChangeForm(
            current_password="pw-Alice-2026!",
            new_password=oversized,
        )
