from datetime import date
from typing import Any


_FILTROS_ESTADO = {
    "PRESENTE": "UPPER(COALESCE(ea.nombre, '')) LIKE '%PRESENTE%'",
    "FALTA": (
        "UPPER(COALESCE(ea.nombre, '')) LIKE '%AUSENTE%' "
        "AND UPPER(COALESCE(ea.nombre, '')) NOT LIKE '%JUSTIFICADO%'"
    ),
    "JUSTIFICADO": "UPPER(COALESCE(ea.nombre, '')) LIKE '%JUSTIFICADO%'",
    "RETRASO": (
        "UPPER(COALESCE(ea.nombre, '')) LIKE '%TARDANZA%' "
        "OR UPPER(COALESCE(ea.nombre, '')) LIKE '%RETRASO%'"
    ),
    "LICENCIA": (
        "UPPER(COALESCE(ea.nombre, '')) LIKE '%JUSTIFICADO%' "
        "OR UPPER(COALESCE(ee.nombre, '')) LIKE '%LICENCIA%'"
    ),
    "CONGELADO": (
        "UPPER(COALESCE(ee.nombre, '')) LIKE '%CONGELADO%' "
        "OR UPPER(COALESCE(ee.nombre, '')) LIKE '%CONGELA%'"
    ),
    "ABANDONO": (
        "UPPER(COALESCE(ea.nombre, '')) LIKE '%ABANDONO%' "
        "OR UPPER(COALESCE(ee.nombre, '')) LIKE '%ABANDONO%'"
    ),
}


def build_asistencia_filtros(
    *,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    estudiante_id: int | None = None,
    estudiante_q: str | None = None,
    oferta_asignatura_id: int | None = None,
    periodo_academico_id: int | None = None,
    periodo_ids: list[int] | None = None,
    carrera_id: int | None = None,
    carrera_ids: list[int] | None = None,
    asignatura_nombres: list[str] | None = None,
    estados: list[str] | None = None,
) -> tuple[str, dict[str, Any]]:
    clauses = [
        "da.eliminado_en IS NULL",
        "sa.eliminado_en IS NULL",
        "oa.eliminado_en IS NULL",
        "e.eliminado_en IS NULL",
    ]
    params: dict[str, Any] = {}

    for column, value, param in (
        ("sa.fecha_clase >= :fecha_desde", fecha_desde, "fecha_desde"),
        ("sa.fecha_clase <= :fecha_hasta", fecha_hasta, "fecha_hasta"),
        ("da.estudiante_id = :estudiante_id", estudiante_id, "estudiante_id"),
        ("sa.oferta_asignatura_id = :oferta_asignatura_id", oferta_asignatura_id, "oferta_asignatura_id"),
        ("oa.periodo_academico_id = :periodo_academico_id", periodo_academico_id, "periodo_academico_id"),
        ("oa.carrera_id = :carrera_id", carrera_id, "carrera_id"),
    ):
        if value is not None:
            clauses.append(column)
            params[param] = value

    if estudiante_q and estudiante_q.strip():
        clauses.append(
            "(LOWER(e.nombre_completo) LIKE LOWER(:estudiante_q) "
            "OR LOWER(COALESCE(e.cedula_identidad, '')) LIKE LOWER(:estudiante_q))"
        )
        params["estudiante_q"] = f"%{estudiante_q.strip()}%"

    if periodo_ids:
        clauses.append("oa.periodo_academico_id = ANY(:periodo_ids)")
        params["periodo_ids"] = periodo_ids
    if carrera_ids:
        clauses.append("oa.carrera_id = ANY(:carrera_ids)")
        params["carrera_ids"] = carrera_ids
    if asignatura_nombres:
        clauses.append("UPPER(TRIM(asig.nombre)) = ANY(:asignatura_nombres)")
        params["asignatura_nombres"] = [nombre.strip().upper() for nombre in asignatura_nombres]
    if estados:
        unknown = set(estados) - _FILTROS_ESTADO.keys()
        if unknown:
            raise ValueError(f"Estados de asistencia no reconocidos: {', '.join(sorted(unknown))}")
        clauses.append("(" + " OR ".join(_FILTROS_ESTADO[estado] for estado in estados) + ")")

    return " AND ".join(clauses), params
