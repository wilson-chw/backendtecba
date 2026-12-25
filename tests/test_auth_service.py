import pytest
from fastapi import HTTPException

from app.services import auth_service


class _FakeResult:
    def __init__(self, row: dict | None) -> None:
        self._row = row

    def mappings(self) -> "_FakeResult":
        return self

    def first(self) -> dict | None:
        return self._row

    def scalar(self):
        # authenticate_user consulta si el usuario tambien tiene rol DOCENTE.
        return False


class _FakeSession:
    def __init__(self, row: dict | None) -> None:
        self._row = row

    def execute(self, *_args, **_kwargs) -> _FakeResult:
        return _FakeResult(self._row)


def test_authenticate_user_rejects_plain_text_temporary_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        auth_service,
        "_resolve_auth_mapping",
        lambda: {
            "id": "id",
            "username": "nombre_usuario",
            "full_name": "nombre_completo",
            "role_id": None,
            "password_hash": "hash_contrasena",
            "is_active": "activo",
            "deleted_at": "eliminado_en",
            "role_name": None,
            "role_code": None,
            "user_role_table": None,
            "user_role_user_id": None,
            "user_role_role_id": None,
        },
    )

    row = {
        "auth_id": 1,
        "auth_username": "admin",
        "auth_full_name": "Admin",
        "auth_password_hash": "Admin123*",
        "auth_role_id": None,
        "auth_role_name": None,
    }

    with pytest.raises(HTTPException) as exc_info:
        auth_service.authenticate_user(_FakeSession(row), "admin", "Admin123*")

    assert exc_info.value.status_code == 401


def test_authenticate_user_returns_stable_role_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        auth_service,
        "_resolve_auth_mapping",
        lambda: {
            "id": "id",
            "username": "nombre_usuario",
            "full_name": "nombre_completo",
            "role_id": "rol_id",
            "password_hash": "hash_contrasena",
            "is_active": "activo",
            "deleted_at": "eliminado_en",
            "role_name": "nombre",
            "role_code": "codigo",
            "user_role_table": None,
            "user_role_user_id": None,
            "user_role_role_id": None,
        },
    )
    monkeypatch.setattr(auth_service, "verify_password", lambda plain, hashed: plain == "Admin123*" and hashed == "$2fake")
    monkeypatch.setattr(auth_service, "create_access_token", lambda subject, extra_claims: f"{subject}:{extra_claims['role_code']}")

    row = {
        "auth_id": 2,
        "auth_username": "asistente_academico",
        "auth_full_name": "Asistente Academico",
        "auth_password_hash": "$2fake",
        "auth_role_id": 2,
        "auth_role_name": "Asistente Academico",
        "auth_role_code": "ASISTENTE_ACADEMICO",
    }

    response = auth_service.authenticate_user(_FakeSession(row), "asistente_academico", "Admin123*")

    assert response.access_token == "asistente_academico:ASISTENTE_ACADEMICO"
    assert response.user.role_id == 2
    assert response.user.rol_codigo == "ASISTENTE_ACADEMICO"
    assert response.user.rol_nombre == "Asistente Academico"
