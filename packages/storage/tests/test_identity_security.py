import pytest

from testos_storage.security import (
    create_session_token,
    hash_password,
    hash_token,
    verify_password,
)


def test_password_hash_round_trip() -> None:
    encoded = hash_password("correct horse battery staple")
    assert encoded.startswith("pbkdf2_sha256$600000$")
    assert verify_password("correct horse battery staple", encoded)
    assert not verify_password("wrong password", encoded)


def test_password_hash_uses_random_salt() -> None:
    first = hash_password("correct horse battery staple")
    second = hash_password("correct horse battery staple")
    assert first != second


@pytest.mark.parametrize("encoded", ["", "plaintext", "pbkdf2_sha256$1$00$00", "md5$abc"])
def test_malformed_password_hash_is_rejected(encoded: str) -> None:
    assert not verify_password("correct horse battery staple", encoded)


def test_short_password_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least 12"):
        hash_password("short")


def test_session_token_is_only_stored_as_hash() -> None:
    token, stored = create_session_token()
    assert len(token) >= 40
    assert token not in stored
    assert stored == hash_token(token)
    assert hash_token(token) == stored
