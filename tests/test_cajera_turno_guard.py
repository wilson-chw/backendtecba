import pytest
from fastapi import HTTPException

from app.api.v1.routes.cajera import _require_turno_si_es_cajero
from app.core.database import get_db
from app.core.deps import get_current_user


class _FakeResult:
    def __init__(self, scalar=None, first_row=None, all_rows=None):
        self._scalar = scalar
        self._first = first_row
        self._all = all_rows or []

    def scalar_one_or_none(self):
        return self._scalar

    def first(self):
        return self._first

    def mappings(self):
        return self

    def all(self):
        return self._all


class _FakeCajaDB:
    def __init__(self, *, turno_id: int | None = None, db_role_code: str | None = None):
        self.turno_id = turno_id
        self.db_role_code = db_role_code

    def execute(self, statement, params=None):
        sql = str(statement)
        if "FROM sgetecba.turnos_caja" in sql:
            return _FakeResult(first_row=(self.turno_id,) if self.turno_id is not None else None)
        if "FROM sgetecba.usuario_roles" in sql:
            return _FakeResult(scalar=self.db_role_code)
        if "FROM sgetecba.estudiantes e" in sql:
            return _FakeResult(
                first_row={
                    "id": 10,
                    "nombre_completo": "Estudiante Demo",
                    "cedula_identidad": "123456",
                    "activo": True,
                    "estado_estudiante_codigo": "ACTIVO",
                    "estado_estudiante_nombre": "Activo",
                }
            )
        if "FROM sgetecba.planes_pago_estudiante p" in sql and "WHERE p.id = :id" in sql:
            return _FakeResult(
                first_row={
                    "id": 1,
                    "estudiante_id": 10,
                    "matriculacion_id": 5,
                    "total_plan": 1000.0,
                    "total_beca": 0.0,
                    "estudiante_activo": True,
                    "estado_estudiante_codigo": "ACTIVO",
                    "estado_estudiante_nombre": "Activo",
                }
            )
        if "FROM sgetecba.planes_pago_estudiante" in sql and "WHERE id = :id" in sql:
            return _FakeResult(
                first_row={
                    "id": 1,
                    "estudiante_id": 10,
                    "matriculacion_id": 5,
                    "total_plan": 1000.0,
                    "total_pagado": 0.0,
                    "total_beca": 0.0,
                    "saldo": 1000.0,
                }
            )
        return _FakeResult(all_rows=[])


def test_require_turno_blocks_cajas_without_open_turno() -> None:
    db = _FakeCajaDB(turno_id=None)
    with pytest.raises(HTTPException) as exc:
        _require_turno_si_es_cajero(db, {"user_id": 55, "role_code": "CAJAS"})
    assert exc.value.status_code == 400
    assert "Jornada no iniciada" in exc.value.detail


def test_require_turno_allows_cajas_with_open_turno() -> None:
    db = _FakeCajaDB(turno_id=99)
    _require_turno_si_es_cajero(db, {"user_id": 55, "role_code": "CAJAS"})


def test_require_turno_fallback_to_usuario_roles_when_role_code_missing() -> None:
    db = _FakeCajaDB(turno_id=None, db_role_code="CAJAS")
    with pytest.raises(HTTPException) as exc:
        _require_turno_si_es_cajero(db, {"user_id": 55})
    assert exc.value.status_code == 400
    assert "Jornada no iniciada" in exc.value.detail


@pytest.mark.parametrize("role_code", ["ADMIN", "ADMIN_CAJERA"])
def test_require_turno_does_not_block_admins_without_turno(role_code: str) -> None:
    db = _FakeCajaDB(turno_id=None)
    _require_turno_si_es_cajero(db, {"user_id": 1, "role_code": role_code})


def test_cajas_can_view_plans_but_cannot_register_payments_without_open_turno(client) -> None:
    from app.main import app

    fake_db = _FakeCajaDB(turno_id=None)
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_current_user] = lambda: {
        "user_id": 77,
        "role_code": "CAJAS",
        "role_name": "Cajas",
        "sub": "cajero1",
    }
    try:
        # Ver planes debe funcionar sin iniciar jornada
        planes_res = client.get("/api/v1/cajera/planes")
        assert planes_res.status_code == 200
        assert planes_res.json() == []

        # Operaciones de cobro/registro deben exigir jornada iniciada
        cobro_res = client.post(
            "/api/v1/cajera/pagos",
            json={
                "estudiante_id": 10,
                "concepto": "GARANTIA",
                "monto": 50,
                "metodo_pago": "EFECTIVO",
            },
        )
        assert cobro_res.status_code == 400
        assert "Jornada no iniciada" in cobro_res.json()["detail"]

        plan_pago_res = client.post(
            "/api/v1/cajera/planes/1/pagos",
            json={
                "items": [{"item_id": 1, "monto": 100}],
                "metodo_pago": "EFECTIVO",
            },
        )
        assert plan_pago_res.status_code == 400
        assert "Jornada no iniciada" in plan_pago_res.json()["detail"]

        cargo_res = client.post(
            "/api/v1/cajera/planes/1/agregar-cargo",
            json={
                "descripcion": "KARDEX",
                "monto": 30,
                "cobrar_inmediato": False,
            },
        )
        assert cargo_res.status_code == 400
        assert "Jornada no iniciada" in cargo_res.json()["detail"]

        rapido_res = client.post(
            "/api/v1/cajera/registrar-cobro",
            json={
                "estudiante_id": 10,
                "carrera_id": 1,
                "inscripcion_ids": [1],
                "concepto": "CUOTA",
                "metodo_pago": "EFECTIVO",
                "monto_total": 100,
            },
        )
        assert rapido_res.status_code == 400
        assert "Jornada no iniciada" in rapido_res.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_admin_cajera_not_blocked_by_missing_turno_on_registrar_cobro(client) -> None:
    from app.main import app

    fake_db = _FakeCajaDB(turno_id=None)
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_current_user] = lambda: {
        "user_id": 2,
        "role_code": "ADMIN_CAJERA",
        "role_name": "Admin Cajera",
        "sub": "admincajera",
    }
    try:
        res = client.post(
            "/api/v1/cajera/registrar-cobro",
            json={
                "estudiante_id": 10,
                "carrera_id": 1,
                "inscripcion_ids": [1],
                "concepto": "CUOTA",
                "metodo_pago": "EFECTIVO",
                "monto_total": 100,
            },
        )
        assert res.status_code == 201
    finally:
        app.dependency_overrides.clear()
