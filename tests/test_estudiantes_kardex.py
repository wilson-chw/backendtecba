from fastapi.testclient import TestClient
from app.main import app
from app.core.security import create_access_token


def test_mi_kardex_unauthorized():
    client = TestClient(app)
    response = client.get("/api/v1/estudiantes/mi-kardex")
    assert response.status_code == 401


def test_mi_kardex_pdf_unauthorized():
    client = TestClient(app)
    response = client.get("/api/v1/estudiantes/mi-kardex/pdf")
    assert response.status_code == 401


def test_mi_kardex_authorized():
    client = TestClient(app)
    # Token de estudiante
    token = create_access_token("6919", extra_claims={"user_id": 6919, "role_code": "ESTUDIANTE", "role_name": "Estudiante"})
    response = client.get("/api/v1/estudiantes/mi-kardex", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert "estudiante" in data
    assert "resumen" in data
    assert "materias" in data
    assert "gestiones_disponibles" in data
    assert "periodos_disponibles" in data
    assert isinstance(data["materias"], list)
    assert all(materia["inscripcion_id"] is not None for materia in data["materias"])


def test_mi_kardex_pdf_authorized():
    client = TestClient(app)
    token = create_access_token("6919", extra_claims={"user_id": 6919, "role_code": "ESTUDIANTE", "role_name": "Estudiante"})
    response = client.get("/api/v1/estudiantes/mi-kardex/pdf", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
