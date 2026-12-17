from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, DOCENTE_ONLY_ROLES, INSCRIPTION_ROLES, ROLE_MKT
from app.schemas.dashboard import DashboardResumen, DashboardDocenteResumen, DashboardMKTResumen
from app.services.dashboard_service import get_dashboard_resumen, get_dashboard_docente_resumen, get_dashboard_mkt_resumen
from app.services.licencias_service import licencia_dict, sincronizar_licencias

router = APIRouter()


@router.get("/resumen", response_model=DashboardResumen)
def dashboard_resumen(
    periodos: Optional[str] = Query(None, description="IDs de períodos académicos separados por coma"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> DashboardResumen:
    periodos_ids: list[int] | None = None
    if periodos:
        parsed = [int(x.strip()) for x in periodos.split(",") if x.strip().isdigit()]
        if parsed:
            periodos_ids = parsed
    return get_dashboard_resumen(db, periodos_ids=periodos_ids)


@router.get("/docente/resumen", response_model=DashboardDocenteResumen)
def dashboard_docente_resumen(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*DOCENTE_ONLY_ROLES)),
) -> DashboardDocenteResumen:
    return get_dashboard_docente_resumen(db)


@router.get("/mkt/resumen", response_model=DashboardMKTResumen)
def dashboard_mkt_resumen(
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> DashboardMKTResumen:
    filtro_registrador = (
        current_user["user_id"]
        if current_user.get("role_code") == ROLE_MKT
        else None
    )
    return get_dashboard_mkt_resumen(db, registrado_por_id=filtro_registrador)


@router.get("/academico-resumen")
def dashboard_academico_resumen_periodos(
    periodos: Optional[str] = Query(default=None, description="IDs de períodos separados por coma"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> dict:
    """Resumen académico por períodos seleccionados con desglose de estudiantes."""
    sincronizar_licencias(db, commit=True)
    periodos_rows = db.execute(
        text("""
            SELECT id, nombre, codigo, COALESCE(activo, false) AS activo, COALESCE(actual, false) AS actual
            FROM sgetecba.periodos_academicos
            WHERE eliminado_en IS NULL
            ORDER BY actual DESC, activo DESC, id DESC
        """)
    ).mappings().all()

    periodos_disponibles = [
        {
            "id": int(p["id"]),
            "nombre": p["nombre"],
            "codigo": p["codigo"],
            "activo": bool(p["activo"]),
            "actual": bool(p["actual"]),
        }
        for p in periodos_rows
    ]

    p_ids: list[int] = []
    if periodos:
        for val in periodos.split(","):
            s = val.strip()
            if s.isdigit():
                p_ids.append(int(s))
    if not p_ids:
        p_ids = [p["id"] for p in periodos_disponibles if p["actual"] or p["activo"]]
        if not p_ids and periodos_disponibles:
            p_ids = [periodos_disponibles[0]["id"]]

    if not p_ids:
        return {
            "periodos_disponibles": [],
            "periodos_seleccionados": [],
            "total_inscritos": 0,
            "regulares": 0,
            "con_plan_pagos": 0,
            "becados": 0,
            "abandonos": 0,
            "congelados": 0,
            "licencias": 0,
            "licencias_vigentes": 0,
            "licencias_programadas": 0,
            "licencias_sin_fechas": 0,
            "estudiantes": [],
        }

    stmt = text("""
        SELECT DISTINCT ON (e.id)
            e.id AS estudiante_id,
            e.nombre_completo,
            COALESCE(e.cedula_identidad, '') AS cedula_identidad,
            COALESCE(e.codigo_estudiante, '') AS codigo_estudiante,
            COALESCE(ee.codigo, 'INSCRITO') AS estado_codigo,
            COALESCE(ee.nombre, 'Inscripto') AS estado_nombre,
            COALESCE(c.nombre, 'Sin Carrera') AS carrera_nombre,
            COALESCE(t.nombre, 'Sin Turno') AS turno_nombre,
            COALESCE(g.codigo, g.nombre, 'Sin Grupo') AS grupo_nombre,
            (p.id IS NOT NULL) AS tiene_plan,
            (b.id IS NOT NULL) AS es_becado,
            lic.id AS licencia_id,
            lic.fecha_inicio AS licencia_fecha_inicio,
            lic.fecha_fin AS licencia_fecha_fin,
            lic.motivo AS licencia_motivo
        FROM sgetecba.estudiantes e
        JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        LEFT JOIN sgetecba.matriculaciones m
            ON m.estudiante_id = e.id
            AND m.periodo_academico_id IN :pids
            AND m.eliminado_en IS NULL
        LEFT JOIN sgetecba.planes_pago_estudiante p
            ON p.estudiante_id = e.id
            AND p.periodo_academico_id IN :pids
            AND p.eliminado_en IS NULL
        LEFT JOIN sgetecba.carreras c ON c.id = COALESCE(p.carrera_id, m.carrera_id, e.carrera_id)
        LEFT JOIN sgetecba.turnos t ON t.id = COALESCE(m.turno_id, e.turno_id)
        LEFT JOIN sgetecba.grupos g ON g.id = COALESCE(m.grupo_id, e.grupo_id)
        LEFT JOIN LATERAL (
            SELECT be.id
            FROM sgetecba.becas_estudiante be
            WHERE be.estudiante_id = e.id AND be.activo = true AND be.eliminado_en IS NULL
            ORDER BY be.id DESC LIMIT 1
        ) b ON TRUE
        LEFT JOIN LATERAL (
            SELECT l.id, l.fecha_inicio, l.fecha_fin, l.motivo
            FROM sgetecba.licencias_estudiantes l
            WHERE l.estudiante_id = e.id
              AND l.activo = TRUE
              AND l.eliminado_en IS NULL
            ORDER BY
                CASE
                    WHEN CURRENT_DATE BETWEEN l.fecha_inicio AND l.fecha_fin THEN 0
                    WHEN l.fecha_inicio > CURRENT_DATE THEN 1
                    ELSE 2
                END,
                l.fecha_inicio DESC,
                l.id DESC
            LIMIT 1
        ) lic ON TRUE
        WHERE (m.id IS NOT NULL OR p.id IS NOT NULL)
          AND e.eliminado_en IS NULL
        ORDER BY e.id, p.id DESC
    """).bindparams(bindparam("pids", expanding=True))

    rows = db.execute(stmt, {"pids": p_ids}).mappings().all()

    estudiantes = []
    total_inscritos = 0
    regulares = 0
    con_plan_pagos = 0
    becados = 0
    abandonos = 0
    congelados = 0
    licencias = 0
    licencias_vigentes = 0
    licencias_programadas = 0
    licencias_sin_fechas = 0
    carreras_count: dict[str, int] = {}
    grupos_count: dict[tuple[str, str, str], int] = {}

    for r in rows:
        st = (r["estado_codigo"] or "INSCRITO").upper()
        tiene_plan = bool(r["tiene_plan"])
        es_becado = bool(r["es_becado"])
        lic_info = (
            licencia_dict(
                r["licencia_fecha_inicio"],
                r["licencia_fecha_fin"],
                r["licencia_motivo"],
                int(r["licencia_id"]) if r["licencia_id"] is not None else None,
            )
            if st == "LICENCIA"
            else None
        )

        if st == "INSCRITO":
            total_inscritos += 1
            if not es_becado:
                regulares += 1
        elif st == "ABANDONO":
            abandonos += 1
        elif st == "CONGELADO":
            congelados += 1
        elif st == "LICENCIA":
            licencias += 1
            lic_estado = (lic_info or {}).get("licencia_estado") or "SIN_FECHAS"
            if lic_estado == "VIGENTE":
                licencias_vigentes += 1
            elif lic_estado == "PROGRAMADA":
                licencias_programadas += 1
            else:
                licencias_sin_fechas += 1

        if tiene_plan:
            con_plan_pagos += 1
        if es_becado:
            becados += 1

        cname = r["carrera_nombre"]
        gname = r["grupo_nombre"]
        tname = r["turno_nombre"]
        carreras_count[cname] = carreras_count.get(cname, 0) + 1
        grupos_count[(cname, gname, tname)] = grupos_count.get((cname, gname, tname), 0) + 1

        estudiantes.append({
            "estudiante_id": int(r["estudiante_id"]),
            "nombre_completo": r["nombre_completo"],
            "cedula_identidad": r["cedula_identidad"],
            "codigo_estudiante": r["codigo_estudiante"],
            "estado_codigo": st,
            "estado_nombre": r["estado_nombre"],
            "carrera_nombre": r["carrera_nombre"],
            "tiene_plan": tiene_plan,
            "es_becado": es_becado,
            "licencia_id": (lic_info or {}).get("licencia_id"),
            "licencia_fecha_inicio": (lic_info or {}).get("licencia_fecha_inicio"),
            "licencia_fecha_fin": (lic_info or {}).get("licencia_fecha_fin"),
            "licencia_retorno": (lic_info or {}).get("licencia_retorno"),
            "licencia_motivo": (lic_info or {}).get("licencia_motivo"),
            "licencia_estado": (lic_info or {}).get("licencia_estado") or ("SIN_FECHAS" if st == "LICENCIA" else None),
            "es_licencia_vigente": bool((lic_info or {}).get("es_licencia_vigente")),
        })

    return {
        "periodos_disponibles": periodos_disponibles,
        "periodos_seleccionados": p_ids,
        "total_inscritos": total_inscritos,
        "regulares": regulares,
        "con_plan_pagos": con_plan_pagos,
        "becados": becados,
        "abandonos": abandonos,
        "congelados": congelados,
        "licencias": licencias,
        "licencias_vigentes": licencias_vigentes,
        "licencias_programadas": licencias_programadas,
        "licencias_sin_fechas": licencias_sin_fechas,
        "carreras_resumen": [
            {"carrera_nombre": k, "cantidad": v}
            for k, v in sorted(carreras_count.items(), key=lambda x: x[1], reverse=True)
        ],
        "carreras_detalle": [
            {"carrera_nombre": k[0], "grupo_nombre": k[1], "turno_nombre": k[2], "cantidad": v}
            for k, v in sorted(grupos_count.items(), key=lambda x: (x[0][0], -x[1]))
        ],
        "estudiantes": estudiantes,
    }