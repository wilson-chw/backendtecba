from datetime import date, timedelta

from app.api.v1.routes.estudiantes import (
    _build_cuota_notifications,
    _build_partial_grade_notifications,
)


def test_includes_every_unpaid_installment_with_remaining_balance() -> None:
    today = date(2026, 12, 22)
    items = [
        {
            "id": 1,
            "nro_cuota": 1,
            "descripcion": "Cuota vencida",
            "fecha_vencimiento": today - timedelta(days=1),
            "monto": 100,
            "monto_pagado": 25,
            "monto_beca": 0,
            "monto_descuento": 0,
        },
        {
            "id": 2,
            "nro_cuota": 2,
            "descripcion": "Cuota próxima",
            "fecha_vencimiento": today + timedelta(days=3),
            "monto": 200,
            "monto_pagado": 50,
            "monto_beca": 25,
            "monto_descuento": 0,
        },
        {
            "id": 3,
            "nro_cuota": 3,
            "descripcion": "Cuota futura",
            "fecha_vencimiento": today + timedelta(days=30),
            "monto": 300,
            "monto_pagado": 0,
            "monto_beca": 0,
            "monto_descuento": 0,
        },
        {
            "id": 4,
            "nro_cuota": 4,
            "descripcion": "Cuota sin vencimiento",
            "fecha_vencimiento": None,
            "monto": 80,
            "monto_pagado": 0,
            "monto_beca": 0,
            "monto_descuento": 0,
        },
        {
            "id": 5,
            "nro_cuota": 5,
            "descripcion": "Cuota pagada",
            "fecha_vencimiento": today + timedelta(days=5),
            "monto": 100,
            "monto_pagado": 100,
            "monto_beca": 0,
            "monto_descuento": 0,
        },
    ]

    notifications = _build_cuota_notifications(items, today)

    assert [notice["id"] for notice in notifications] == [
        "cuota-1",
        "cuota-2",
        "cuota-3",
        "cuota-4",
    ]
    assert notifications[0]["titulo"] == "Tienes una cuota pendiente vencida"
    assert notifications[0]["monto"] == 75
    assert notifications[1]["monto"] == 125
    assert notifications[2]["titulo"] == "Tienes una cuota pendiente"
    assert notifications[2]["monto"] == 300
    assert notifications[3]["fecha"] == "Sin fecha de vencimiento"
    assert notifications[3]["monto"] == 80


def test_notifies_each_locked_partial_and_final_evaluation() -> None:
    notifications = _build_partial_grade_notifications([
        {
            "oferta_asignatura_id": 10,
            "estudiante_id": 20,
            "materia": "Matemática",
            "p1_json": '{"tekno":"12","mitek":"8","etek":"","desing":"5","training":"0"}',
            "p2_json": '{"tekno":"10","mitek":"10","etek":"10"}',
            "p3_json": "{}",
            "ef_json": '{"tekno":"15","mitek":"15"}',
            "p1_locked": True,
            "p2_locked": True,
            "p3_locked": False,
            "ef_locked": True,
            "actualizado_en": date(2026, 12, 22),
        },
    ])

    assert [notice["titulo"] for notice in notifications] == [
        "Se publicó el primer parcial",
        "Se publicó el segundo parcial",
        "Se publicó la evaluación final",
    ]
    assert [notice["descripcion"] for notice in notifications] == [
        "Matemática: Primer parcial — nota 25.",
        "Matemática: Segundo parcial — nota 30.",
        "Matemática: Evaluación final — nota 30.",
    ]
