from app.core.security import (
    create_access_token,
    decode_token,
    hash_password,
    verify_password,
)


def test_password_roundtrip():
    hashed = hash_password("una-contraseña-segura-123")

    assert hashed != "una-contraseña-segura-123"
    assert verify_password("una-contraseña-segura-123", hashed)
    assert not verify_password("otra-contraseña", hashed)


def test_access_token_roundtrip():
    token = create_access_token("user-id")

    payload = decode_token(token, expected_type="access")

    assert payload is not None
    assert payload["sub"] == "user-id"
    assert payload["type"] == "access"
    assert decode_token(token, expected_type="refresh") is None
    assert decode_token("not-a-token") is None
