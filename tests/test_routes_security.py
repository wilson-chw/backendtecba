from typing import Callable

from app.core.deps import get_current_user


def test_dashboard_requires_token(client) -> None:
    response = client.get("/api/v1/dashboard/resumen")
    assert response.status_code == 401


def test_sensitive_routes_require_token(client) -> None:
    secured_requests: list[tuple[str, Callable[..., object], dict]] = [
        ("/api/v1/estudiantes", client.get, {}),
        ("/api/v1/matriculaciones", client.get, {}),
        ("/api/v1/sesiones", client.get, {}),
        ("/api/v1/carreras", client.get, {}),
        ("/api/v1/asignaturas", client.get, {}),
        (
            "/api/v1/importacion",
            client.post,
            {"files": {"file": ("test.xlsx", b"demo", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}},
        ),
    ]

    for _url, method, kwargs in secured_requests:
        response = method(_url, **kwargs)
        assert response.status_code == 401


def test_docente_route_rejects_non_docente_role(client) -> None:
    from app.main import app

    app.dependency_overrides[get_current_user] = lambda: {
        "user_id": 1,
        "role": 1,
        "role_name": "administrador",
        "sub": "admin",
    }
    try:
        response = client.get("/api/v1/docente/mis-asignaturas")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403


def test_direction_cannot_write_catalogs_or_import(client) -> None:
    from app.main import app

    app.dependency_overrides[get_current_user] = lambda: {
        "user_id": 7,
        "role": 3,
        "role_name": "dirección / gerencia",
        "sub": "direccion.demo",
    }
    try:
        carrera_response = client.post(
            "/api/v1/carreras",
            json={"codigo": "QA-01", "nombre": "QA Carrera"},
        )
        asignatura_response = client.post(
            "/api/v1/asignaturas",
            json={"codigo": "QA-ASIG-01", "nombre": "QA Asignatura"},
        )
        import_response = client.post(
            "/api/v1/importacion",
            files={"file": ("test.xlsx", b"demo", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
    finally:
        app.dependency_overrides.clear()

    assert carrera_response.status_code == 403
    assert asignatura_response.status_code == 403
    assert import_response.status_code == 403


def test_assistant_academic_can_create_docente_assignment(client) -> None:
    from app.core.database import get_db
    from app.main import app

    class EmptyResult:
        def first(self):
            return None

    class EmptyDatabase:
        def execute(self, *_args, **_kwargs):
            return EmptyResult()

    app.dependency_overrides[get_current_user] = lambda: {
        "user_id": 7,
        "role_code": "ASISTENTE_ACADEMICO",
        "role_name": "Asistente Académico",
        "sub": "asistente.demo",
    }
    app.dependency_overrides[get_db] = EmptyDatabase
    try:
        response = client.post(
            "/api/v1/docentes/asignaciones",
            json={"docente_id": 1, "oferta_asignatura_id": 1},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404
    assert response.json()["detail"] == "Docente no encontrado."
