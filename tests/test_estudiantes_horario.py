from fastapi.testclient import TestClient
from app.main import app
from app.core.security import create_access_token
from app.api.v1.routes.estudiantes import _build_estudiante_horario_dict


def test_mi_horario_unauthorized():
    client = TestClient(app)
    response = client.get("/api/v1/estudiantes/mi-horario")
    assert response.status_code == 401


def test_mi_horario_authorized_6714():
    client = TestClient(app)
    token = create_access_token("6714", extra_claims={"user_id": 6714, "role_code": "ESTUDIANTE", "role_name": "Estudiante"})
    response = client.get("/api/v1/estudiantes/mi-horario", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert "estudiante" in data
    assert data["estudiante"]["id"] == 6714
    assert "resumen" in data
    assert data["resumen"]["materias_inscritas"] > 0
    assert "periodos_disponibles" in data
    assert "horario_semanal" in data
    assert "materias" in data
    assert isinstance(data["horario_semanal"], list)
    # Verificar que el nombre del docente exista en cada bloque de horario
    for h in data["horario_semanal"]:
        assert "docente_nombre" in h
        assert "asignatura_nombre" in h
        assert "dia_semana" in h
        assert "hora_inicio" in h
        assert "hora_fin" in h


def test_mi_horario_authorized_sin_horarios_6919():
    client = TestClient(app)
    token = create_access_token("6919", extra_claims={"user_id": 6919, "role_code": "ESTUDIANTE", "role_name": "Estudiante"})
    response = client.get("/api/v1/estudiantes/mi-horario", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert "estudiante" in data
    assert data["estudiante"]["id"] == 6919
    assert "resumen" in data
    assert "horario_semanal" in data
    assert "materias" in data


def test_mi_horario_resuelve_perfil_por_identificador_si_user_id_no_coincide():
    estudiante = {
        "id": 6714,
        "cedula_identidad": "123456",
        "emision_ci": None,
        "extension_ci": None,
        "nombres": "Estudiante",
        "apellido_paterno": None,
        "apellido_materno": None,
        "nombre_completo": "Estudiante de Prueba",
        "codigo_estudiante": "EST-6714",
        "matricula_id": None,
        "numero_matricula": None,
        "carrera_id": None,
        "carrera_nombre": None,
        "facultad_id": None,
        "facultad_nombre": None,
        "periodo_id": None,
        "periodo_nombre": None,
        "gestion": None,
        "turno_nombre": None,
        "grupo_nombre": None,
    }

    class FakeResult:
        def __init__(self, row=None):
            self.row = row

        def mappings(self):
            return self

        def first(self):
            return self.row

        def all(self):
            return []

    class FakeDB:
        def __init__(self):
            self.calls = []

        def execute(self, query, params):
            self.calls.append((str(query), params))
            return FakeResult(estudiante if len(self.calls) == 1 else None)

    db = FakeDB()
    result = _build_estudiante_horario_dict(
        db,
        user_id=9012,
        student_identifier="estudiante@example.test",
    )

    assert result["estudiante"]["id"] == 6714
    assert db.calls[0][1] == {
        "eid": 9012,
        "student_identifier": "estudiante@example.test",
    }
    assert db.calls[1][1]["eid"] == 6714
    assert db.calls[2][1]["eid"] == 6714
