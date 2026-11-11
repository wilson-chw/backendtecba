from datetime import timedelta

from app.core.security import create_access_token, decode_access_token, get_password_hash, verify_password


def test_password_hash_roundtrip() -> None:
    password = "Admin123*"
    password_hash = get_password_hash(password)

    # El helper sólo debe validar hashes seguros generados por bcrypt.
    assert password_hash.startswith("$2")
    assert verify_password(password, password_hash) is True
    assert verify_password("incorrecta", password_hash) is False


def test_plain_text_password_is_not_accepted_as_hash() -> None:
    # Un valor arbitrario en texto plano no debe tratarse como un hash válido.
    assert verify_password("Admin123*", "texto-plano") is False


def test_access_token_roundtrip() -> None:
    token = create_access_token(
        subject="admin",
        expires_delta=timedelta(minutes=5),
        extra_claims={"user_id": 1, "role_name": "administrador"},
    )

    payload = decode_access_token(token)

    assert payload["sub"] == "admin"
    assert payload["user_id"] == 1
    assert payload["role_name"] == "administrador"
