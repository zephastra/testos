import pytest
from pydantic import ValidationError
from testos_contracts import MemberInput, PasswordInput


def test_member_requires_explicit_role() -> None:
    with pytest.raises(ValidationError):
        MemberInput(email="user@example.com", display_name="User", roles=frozenset())


def test_owner_role_cannot_be_combined() -> None:
    with pytest.raises(ValidationError, match="must not be combined"):
        MemberInput(
            email="user@example.com", display_name="User", roles=frozenset({"owner", "admin"})
        )


def test_password_is_not_in_repr() -> None:
    value = PasswordInput(password="a-long-secret-password")
    assert "a-long-secret-password" not in repr(value)
