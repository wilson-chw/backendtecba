from fastapi.testclient import TestClient
from app.main import app
from app.core.security import create_access_token


def test_estado_cuenta_unauthorized():
    client = TestClient(app)
    response = client.get("/api/v1/estudiantes/estado-cuenta")
    assert response.status_code == 401


def test_estado_cuenta_authorized_6919():
    client = TestClient(app)
    token = create_access_token("6919", extra_claims={"user_id": 6919, "role_code": "ESTUDIANTE", "role_name": "Estudiante"})
    response = client.get("/api/v1/estudiantes/estado-cuenta", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert "estudiante" in data
    assert data["estudiante"]["id"] == 6919
    assert "resumen_plan" in data
    assert "cronograma_cuotas" in data
    assert "historial_pagos" in data
    assert "becas_descuentos" in data
    assert "otros_ingresos" in data
    assert "gestiones_disponibles" in data
    assert "gestion_activa" in data
    # El estudiante 6919 tiene un plan de pagos completado
    assert data["tiene_plan"] is True
    assert data["resumen_plan"]["total_plan"] > 0
    assert data["resumen_plan"]["total_pagado"] > 0
    assert len(data["cronograma_cuotas"]) > 0
    assert len(data["historial_pagos"]) > 0


def test_estado_cuenta_authorized_6714():
    client = TestClient(app)
    token = create_access_token("6714", extra_claims={"user_id": 6714, "role_code": "ESTUDIANTE", "role_name": "Estudiante"})
    response = client.get("/api/v1/estudiantes/estado-cuenta", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert "estudiante" in data
    assert data["estudiante"]["id"] == 6714
    assert data["tiene_plan"] is True
    assert data["resumen_plan"]["saldo_pendiente"] > 0
