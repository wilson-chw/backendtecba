# D:\work Mio\izi\sgetecba\backend\app\api\v1\routes\reportes.py

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import text
from sqlalchemy.orm import Session

import io

from reportlab.lib import colors as rl_colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.deps import get_current_user, get_db, require_roles
from app.core.roles import (
    ROLE_DOCENTE,
    ROLE_ADMIN,
    ROLE_DIRECCION,
    ACADEMIC_READ_ROLES,
    GERENCIAL_READ_ROLES,
    HORARIO_CLASES_READ_ROLES,
)
from app.services.planilla_pdf import generar_planilla_sesion
from app.services.horario_clases_pdf import generar_pdf_horario_clases
from app.services.pdf_utils import NARANJA as _NARANJA, encabezado_institucional, caja_resumen
from app.api.v1.routes.matriculaciones import _SELECT_MATRICULACION

router = APIRouter()

UMBRAL_OBSERVACION = 30
UMBRAL_EMERGENCIA  = 50
UMBRAL_CRITICO     = 70


def _nivel_alerta(pct_faltas: float) -> dict:
    if pct_faltas > UMBRAL_CRITICO:
        return {"nivel": "CRITICO",     "color": "#EF4444", "etiqueta": "🔴 Crítico"}
    if pct_faltas > UMBRAL_EMERGENCIA:
        return {"nivel": "EMERGENCIA",  "color": "#F97316", "etiqueta": "🟠 Emergencia"}
    if pct_faltas > UMBRAL_OBSERVACION:
        return {"nivel": "OBSERVACION", "color": "#EAB308", "etiqueta": "🟡 Observación"}
    return         {"nivel": "NORMAL",  "color": "#22C55E", "etiqueta": "🟢 Normal"}


# ---------------------------------------------------------------------------
# REPORTE 1 — Estudiante individual
# ---------------------------------------------------------------------------
@router.get("/estudiante/{estudiante_id}", summary="Reporte completo de asistencia de un estudiante")
def reporte_estudiante(
    estudiante_id: int,
    oferta_id: int | None = Query(None, description="Filtrar por una oferta concreta"),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> dict:
    rol = current_user.get("role_code", "")

    est_row = db.execute(
        text("""
            SELECT
                e.id,
                e.nombre_completo,
                e.cedula_identidad,
                e.codigo_estudiante,
                e.correo,
                e.phone,
                ee.nombre AS estado_estudiante
            FROM sgetecba.estudiantes e
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            WHERE e.id = :eid AND e.eliminado_en IS NULL
        """),
        {"eid": estudiante_id},
    ).fetchone()

    if not est_row:
        raise HTTPException(status_code=404, detail="Estudiante no encontrado.")

    docente_ofertas: set[int] | None = None
    if rol == ROLE_DOCENTE:
        rows = db.execute(
            text("""
                SELECT ad.oferta_asignatura_id
                FROM sgetecba.asignaciones_docente ad
                JOIN sgetecba.docentes d ON d.id = ad.docente_id
                WHERE d.usuario_id = :uid AND ad.activo = true AND ad.eliminado_en IS NULL
            """),
            {"uid": current_user["user_id"]},
        ).fetchall()
        docente_ofertas = {r[0] for r in rows}

    insc_query = """
        SELECT
            i.id              AS inscripcion_id,
            i.oferta_asignatura_id,
            oa.periodo_academico_id,
            pa.nombre         AS periodo,
            a.nombre          AS asignatura,
            a.codigo          AS asignatura_codigo,
            c.nombre          AS carrera,
            ma.nombre         AS modalidad,
            ei.nombre         AS estado_inscripcion,
            i.fecha_inscripcion,
            i.fecha_baja
        FROM sgetecba.inscripciones i
        JOIN sgetecba.ofertas_asignaturas oa   ON oa.id = i.oferta_asignatura_id
        JOIN sgetecba.asignaturas a             ON a.id  = oa.asignatura_id
        JOIN sgetecba.carreras c                ON c.id  = oa.carrera_id
        JOIN sgetecba.modalidades_academicas ma ON ma.id = oa.modalidad_academica_id
        JOIN sgetecba.periodos_academicos pa    ON pa.id = oa.periodo_academico_id
        LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
        WHERE i.estudiante_id = :eid AND i.eliminado_en IS NULL
    """
    params: dict[str, Any] = {"eid": estudiante_id}

    if oferta_id:
        insc_query += " AND i.oferta_asignatura_id = :oferta_id"
        params["oferta_id"] = oferta_id

    insc_rows = db.execute(text(insc_query), params).fetchall()

    materias: list[dict] = []
    for insc in insc_rows:
        if docente_ofertas is not None and insc.oferta_asignatura_id not in docente_ofertas:
            continue

        sesiones = db.execute(
            text("""
                SELECT
                    sa.id          AS sesion_id,
                    sa.fecha_clase,
                    sa.hora_inicio,
                    sa.hora_fin,
                    sa.estado_sesion,
                    da.id          AS detalle_id,
                    da.estado_asistencia_id,
                    ea.codigo      AS estado_codigo,
                    ea.nombre      AS estado_nombre,
                    ea.cuenta_como_falta,
                    ea.cuenta_como_abandono,
                    da.observacion,
                    f.justificado,
                    f.detalle_justificacion
                FROM sgetecba.sesiones_asistencia sa
                LEFT JOIN sgetecba.detalle_asistencia da
                    ON da.sesion_asistencia_id = sa.id
                    AND da.estudiante_id = :eid
                    AND da.eliminado_en IS NULL
                LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
                LEFT JOIN sgetecba.faltas f ON f.detalle_asistencia_id = da.id AND f.eliminado_en IS NULL
                WHERE sa.oferta_asignatura_id = :oferta_id
                  AND sa.eliminado_en IS NULL
                  AND sa.estado_sesion != 'CANCELADA'
                ORDER BY sa.fecha_clase ASC, sa.hora_inicio ASC
            """),
            {"eid": estudiante_id, "oferta_id": insc.oferta_asignatura_id},
        ).fetchall()

        total_sesiones  = len(sesiones)
        # BUG 1 CORREGIDO: cuenta_como_falta puede ser None cuando no hay detalle_asistencia
        # (sesión existe pero el estudiante no fue registrado). Se usa bool() seguro.
        total_presentes = sum(1 for s in sesiones if s.estado_codigo == "PRESENTE")
        total_faltas    = sum(1 for s in sesiones if s.cuenta_como_falta is True)
        total_abandonos = sum(1 for s in sesiones if s.cuenta_como_abandono is True)
        total_tardanzas = sum(1 for s in sesiones if s.estado_codigo == "TARDANZA")

        pct_faltas     = (total_faltas    / total_sesiones * 100) if total_sesiones > 0 else 0.0
        pct_asistencia = (total_presentes / total_sesiones * 100) if total_sesiones > 0 else 0.0

        detalle_sesiones = [
            {
                "sesion_id":     s.sesion_id,
                "fecha":         str(s.fecha_clase),
                "hora_inicio":   str(s.hora_inicio) if s.hora_inicio else None,
                "hora_fin":      str(s.hora_fin)    if s.hora_fin    else None,
                "estado_sesion": s.estado_sesion,
                "asistencia":    s.estado_nombre if s.estado_nombre else "SIN REGISTRO",
                "falta":         s.cuenta_como_falta is True,
                "justificado":   bool(s.justificado) if s.justificado is not None else False,
                "justificacion": s.detalle_justificacion,
                "observacion":   s.observacion,
            }
            for s in sesiones
        ]

        abandonos = db.execute(
            text("""
                SELECT
                    ae.tipo_abandono,
                    ae.fecha_abandono,
                    ae.observacion,
                    ma.nombre AS motivo
                FROM sgetecba.abandonos_estudiantes ae
                LEFT JOIN sgetecba.motivos_abandono ma ON ma.id = ae.motivo_abandono_id
                WHERE ae.estudiante_id = :eid
                  AND ae.inscripcion_id = :insc_id
                  AND ae.eliminado_en IS NULL
                ORDER BY ae.fecha_abandono DESC
            """),
            {"eid": estudiante_id, "insc_id": insc.inscripcion_id},
        ).fetchall()

        materias.append({
            "inscripcion_id":    insc.inscripcion_id,
            "oferta_id":         insc.oferta_asignatura_id,
            "asignatura":        insc.asignatura,
            "asignatura_codigo": insc.asignatura_codigo,
            "carrera":           insc.carrera,
            "modalidad":         insc.modalidad,
            "periodo":           insc.periodo,
            "estado_inscripcion": insc.estado_inscripcion,
            "fecha_inscripcion": str(insc.fecha_inscripcion) if insc.fecha_inscripcion else None,
            "fecha_baja":        str(insc.fecha_baja) if insc.fecha_baja else None,
            "resumen": {
                "total_sesiones":  total_sesiones,
                "total_presentes": total_presentes,
                "total_faltas":    total_faltas,
                "total_tardanzas": total_tardanzas,
                "total_abandonos": total_abandonos,
                "pct_asistencia":  round(pct_asistencia, 1),
                "pct_faltas":      round(pct_faltas, 1),
                "alerta":          _nivel_alerta(pct_faltas),
            },
            "sesiones": detalle_sesiones,
            "abandonos": [
                {
                    "tipo":        a.tipo_abandono,
                    "fecha":       str(a.fecha_abandono),
                    "motivo":      a.motivo,
                    "observacion": a.observacion,
                }
                for a in abandonos
            ],
        })

    return {
        "generado_en": datetime.utcnow().isoformat(),
        "estudiante": {
            "id":                est_row.id,
            "nombre_completo":   est_row.nombre_completo,
            "cedula_identidad":  est_row.cedula_identidad,
            "codigo_estudiante": est_row.codigo_estudiante,
            "correo":            est_row.correo,
            "phone":             est_row.phone,
            "estado":            est_row.estado_estudiante,
        },
        "total_materias": len(materias),
        "materias": materias,
    }


# ---------------------------------------------------------------------------
# REPORTE 2 — Docente
# ---------------------------------------------------------------------------
@router.get("/docente/{docente_id}", summary="Reporte de clases y asistencia de un docente")
def reporte_docente(
    docente_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> dict:
    rol = current_user.get("role_code", "")

    if rol == ROLE_DOCENTE:
        own = db.execute(
            text("SELECT id FROM sgetecba.docentes WHERE usuario_id = :uid AND eliminado_en IS NULL"),
            {"uid": current_user["user_id"]},
        ).fetchone()
        if not own or own.id != docente_id:
            raise HTTPException(status_code=403, detail="Solo podés ver tu propio reporte.")

    doc_row = db.execute(
        text("""
            SELECT d.id, d.nombres, d.apellidos, d.cedula_identidad,
                   d.correo, d.codigo_docente
            FROM sgetecba.docentes d
            WHERE d.id = :did AND d.eliminado_en IS NULL
        """),
        {"did": docente_id},
    ).fetchone()

    if not doc_row:
        raise HTTPException(status_code=404, detail="Docente no encontrado.")

    asignaciones = db.execute(
        text("""
            SELECT
                ad.id          AS asignacion_id,
                ad.oferta_asignatura_id,
                a.nombre       AS asignatura,
                a.codigo       AS asignatura_codigo,
                c.nombre       AS carrera,
                pa.nombre      AS periodo,
                ma.nombre      AS modalidad,
                ad.fecha_inicio,
                ad.fecha_fin
            FROM sgetecba.asignaciones_docente ad
            JOIN sgetecba.ofertas_asignaturas oa   ON oa.id = ad.oferta_asignatura_id
            JOIN sgetecba.asignaturas a             ON a.id = oa.asignatura_id
            JOIN sgetecba.carreras c                ON c.id = oa.carrera_id
            JOIN sgetecba.periodos_academicos pa    ON pa.id = oa.periodo_academico_id
            JOIN sgetecba.modalidades_academicas ma ON ma.id = oa.modalidad_academica_id
            WHERE ad.docente_id = :did AND ad.eliminado_en IS NULL
            ORDER BY pa.nombre DESC, a.nombre ASC
        """),
        {"did": docente_id},
    ).fetchall()

    materias: list[dict] = []
    for asig in asignaciones:
        sesiones = db.execute(
            text("""
                SELECT
                    sa.id, sa.fecha_clase, sa.hora_inicio, sa.hora_fin,
                    sa.estado_sesion,
                    COUNT(da.id)                                          AS total_registros,
                    SUM(CASE WHEN ea.cuenta_como_falta THEN 1 ELSE 0 END) AS total_faltas,
                    SUM(CASE WHEN ea.codigo = 'PRESENTE' THEN 1 ELSE 0 END) AS presentes
                FROM sgetecba.sesiones_asistencia sa
                LEFT JOIN sgetecba.detalle_asistencia da
                    ON da.sesion_asistencia_id = sa.id AND da.eliminado_en IS NULL
                LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
                WHERE sa.oferta_asignatura_id = :oferta_id
                  AND sa.asignacion_docente_id = :asig_id
                  AND sa.eliminado_en IS NULL
                GROUP BY sa.id
                ORDER BY sa.fecha_clase DESC
            """),
            {"oferta_id": asig.oferta_asignatura_id, "asig_id": asig.asignacion_id},
        ).fetchall()

        alumnos_alerta = db.execute(
            text("""
                SELECT
                    e.id             AS estudiante_id,
                    e.nombre_completo,
                    e.cedula_identidad,
                    COUNT(da.id)                                             AS total_sesiones,
                    SUM(CASE WHEN ea.cuenta_como_falta THEN 1 ELSE 0 END)   AS total_faltas
                FROM sgetecba.inscripciones i
                JOIN sgetecba.estudiantes e ON e.id = i.estudiante_id
                LEFT JOIN sgetecba.sesiones_asistencia sa
                    ON sa.oferta_asignatura_id = i.oferta_asignatura_id
                    AND sa.estado_sesion != 'CANCELADA'
                    AND sa.eliminado_en IS NULL
                LEFT JOIN sgetecba.detalle_asistencia da
                    ON da.sesion_asistencia_id = sa.id
                    AND da.estudiante_id = i.estudiante_id
                    AND da.eliminado_en IS NULL
                LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
                WHERE i.oferta_asignatura_id = :oferta_id
                  AND i.eliminado_en IS NULL
                GROUP BY e.id, e.nombre_completo, e.cedula_identidad
                HAVING COUNT(da.id) > 0
                  AND (SUM(CASE WHEN ea.cuenta_como_falta THEN 1 ELSE 0 END)::float
                       / NULLIF(COUNT(da.id), 0) * 100) > :umbral
                ORDER BY (SUM(CASE WHEN ea.cuenta_como_falta THEN 1 ELSE 0 END)::float
                         / NULLIF(COUNT(da.id), 0)) DESC
            """),
            {"oferta_id": asig.oferta_asignatura_id, "umbral": UMBRAL_OBSERVACION},
        ).fetchall()

        materias.append({
            "asignacion_id":    asig.asignacion_id,
            "oferta_id":        asig.oferta_asignatura_id,
            "asignatura":       asig.asignatura,
            "asignatura_codigo": asig.asignatura_codigo,
            "carrera":          asig.carrera,
            "periodo":          asig.periodo,
            "modalidad":        asig.modalidad,
            "fecha_inicio":     str(asig.fecha_inicio) if asig.fecha_inicio else None,
            "fecha_fin":        str(asig.fecha_fin)    if asig.fecha_fin    else None,
            "resumen_sesiones": {
                "total_sesiones":    len(sesiones),
                "sesiones_cerradas": sum(1 for s in sesiones if s.estado_sesion == "CERRADA"),
                "sesiones_abiertas": sum(1 for s in sesiones if s.estado_sesion == "ABIERTA"),
            },
            "sesiones": [
                {
                    "sesion_id":     s.id,
                    "fecha":         str(s.fecha_clase),
                    "hora_inicio":   str(s.hora_inicio) if s.hora_inicio else None,
                    "hora_fin":      str(s.hora_fin)    if s.hora_fin    else None,
                    "estado":        s.estado_sesion,
                    "total_alumnos": s.total_registros,
                    "presentes":     s.presentes,
                    "faltas":        s.total_faltas,
                }
                for s in sesiones
            ],
            "alumnos_en_alerta": [
                {
                    "estudiante_id":  a.estudiante_id,
                    "nombre":         a.nombre_completo,
                    "cedula":         a.cedula_identidad,
                    "total_sesiones": a.total_sesiones,
                    "total_faltas":   a.total_faltas,
                    # BUG 2 CORREGIDO: a.total_sesiones puede ser 0 aquí a pesar del HAVING
                    # porque HAVING filtra por COUNT(da.id) no por total real de sesiones.
                    # Se usa NULLIF seguro en Python también.
                    "pct_faltas":     round(a.total_faltas / a.total_sesiones * 100, 1) if a.total_sesiones else 0,
                    "alerta":         _nivel_alerta(
                        a.total_faltas / a.total_sesiones * 100 if a.total_sesiones else 0
                    ),
                }
                for a in alumnos_alerta
            ],
        })

    return {
        "generado_en": datetime.utcnow().isoformat(),
        "docente": {
            "id":               doc_row.id,
            "nombre":           f"{doc_row.nombres} {doc_row.apellidos}",
            "cedula_identidad": doc_row.cedula_identidad,
            "correo":           doc_row.correo,
            "codigo_docente":   doc_row.codigo_docente,
        },
        "total_materias": len(materias),
        "materias": materias,
    }


# ---------------------------------------------------------------------------
# REPORTE 3 — Facultad completa
# ---------------------------------------------------------------------------
@router.get("/facultad", summary="Reporte global de asistencia de la facultad")
def reporte_facultad(
    periodo_id: int | None = Query(None, description="Filtrar por período académico"),
    carrera_id: int | None = Query(None, description="Filtrar por carrera"),
    db: Session  = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> dict:
    rol = current_user.get("role_code", "")
    if rol not in (ROLE_ADMIN, ROLE_DIRECCION):
        raise HTTPException(status_code=403, detail="Acceso restringido a Dirección y Administración.")

    filtro_periodo = "AND oa.periodo_academico_id = :periodo_id" if periodo_id else ""
    filtro_carrera = "AND oa.carrera_id = :carrera_id"          if carrera_id  else ""

    params: dict[str, Any] = {}
    if periodo_id:
        params["periodo_id"] = periodo_id
    if carrera_id:
        params["carrera_id"] = carrera_id

    ofertas = db.execute(
        text(f"""
            SELECT
                oa.id              AS oferta_id,
                a.nombre           AS asignatura,
                a.codigo           AS asignatura_codigo,
                c.id               AS carrera_id,
                c.nombre           AS carrera,
                pa.id              AS periodo_id,
                pa.nombre          AS periodo,
                ma.nombre          AS modalidad,
                COUNT(DISTINCT i.id)  AS total_inscriptos,
                COUNT(DISTINCT sa.id) AS total_sesiones,
                SUM(CASE WHEN ea.cuenta_como_falta THEN 1 ELSE 0 END) AS total_faltas_global,
                COUNT(da.id) AS total_registros,
                CONCAT(d.nombres, ' ', d.apellidos) AS docente_nombre
            FROM sgetecba.ofertas_asignaturas oa
            JOIN sgetecba.asignaturas a             ON a.id = oa.asignatura_id
            JOIN sgetecba.carreras c                ON c.id = oa.carrera_id
            JOIN sgetecba.periodos_academicos pa    ON pa.id = oa.periodo_academico_id
            JOIN sgetecba.modalidades_academicas ma ON ma.id = oa.modalidad_academica_id
            LEFT JOIN sgetecba.inscripciones i      ON i.oferta_asignatura_id = oa.id AND i.eliminado_en IS NULL
            LEFT JOIN sgetecba.sesiones_asistencia sa
                ON sa.oferta_asignatura_id = oa.id
                AND sa.estado_sesion != 'CANCELADA'
                AND sa.eliminado_en IS NULL
            LEFT JOIN sgetecba.detalle_asistencia da
                ON da.sesion_asistencia_id = sa.id AND da.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
            LEFT JOIN sgetecba.asignaciones_docente ad
                ON ad.oferta_asignatura_id = oa.id AND ad.activo = true AND ad.eliminado_en IS NULL
            LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
            WHERE oa.eliminado_en IS NULL AND oa.activo = true
            {filtro_periodo}
            {filtro_carrera}
            GROUP BY oa.id, a.nombre, a.codigo, c.id, c.nombre,
                     pa.id, pa.nombre, ma.nombre, d.nombres, d.apellidos
            ORDER BY c.nombre ASC, pa.nombre DESC, a.nombre ASC
        """),
        params,
    ).fetchall()

    alumnos_riesgo = db.execute(
        text(f"""
            SELECT
                e.id              AS estudiante_id,
                e.nombre_completo,
                e.cedula_identidad,
                a.nombre          AS asignatura,
                c.nombre          AS carrera,
                pa.nombre         AS periodo,
                COUNT(da.id)      AS total_sesiones,
                SUM(CASE WHEN ea.cuenta_como_falta THEN 1 ELSE 0 END) AS total_faltas,
                ROUND(
                    SUM(CASE WHEN ea.cuenta_como_falta THEN 1 ELSE 0 END)::numeric
                    / NULLIF(COUNT(da.id), 0) * 100, 1
                ) AS pct_faltas
            FROM sgetecba.inscripciones i
            JOIN sgetecba.estudiantes e          ON e.id = i.estudiante_id
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
            JOIN sgetecba.asignaturas a           ON a.id = oa.asignatura_id
            JOIN sgetecba.carreras c              ON c.id = oa.carrera_id
            JOIN sgetecba.periodos_academicos pa  ON pa.id = oa.periodo_academico_id
            LEFT JOIN sgetecba.sesiones_asistencia sa
                ON sa.oferta_asignatura_id = oa.id
                AND sa.estado_sesion != 'CANCELADA'
                AND sa.eliminado_en IS NULL
            LEFT JOIN sgetecba.detalle_asistencia da
                ON da.sesion_asistencia_id = sa.id
                AND da.estudiante_id = i.estudiante_id
                AND da.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
            WHERE i.eliminado_en IS NULL
              AND oa.eliminado_en IS NULL
            {filtro_periodo}
            {filtro_carrera}
            GROUP BY e.id, e.nombre_completo, e.cedula_identidad,
                     a.nombre, c.nombre, pa.nombre
            HAVING COUNT(da.id) > 0
               AND (SUM(CASE WHEN ea.cuenta_como_falta THEN 1 ELSE 0 END)::float
                    / NULLIF(COUNT(da.id), 0) * 100) > :umbral
            ORDER BY pct_faltas DESC
            LIMIT 200
        """),
        {**params, "umbral": UMBRAL_OBSERVACION},
    ).fetchall()

    carreras_map: dict[int, dict] = {}
    for o in ofertas:
        if o.carrera_id not in carreras_map:
            carreras_map[o.carrera_id] = {
                "carrera_id": o.carrera_id,
                "carrera":    o.carrera,
                "materias":   [],
            }
        # BUG 3 CORREGIDO: total_registros puede ser None cuando no hay detalle_asistencia
        # (oferta sin sesiones). Se usa or 0 en ambos lados para evitar TypeError.
        total_reg = o.total_registros or 0
        total_fal = o.total_faltas_global or 0
        pct_faltas_global = round(total_fal / total_reg * 100, 1) if total_reg > 0 else 0.0

        carreras_map[o.carrera_id]["materias"].append({
            "oferta_id":         o.oferta_id,
            "asignatura":        o.asignatura,
            "asignatura_codigo": o.asignatura_codigo,
            "periodo":           o.periodo,
            "modalidad":         o.modalidad,
            "docente":           o.docente_nombre,
            "total_inscriptos":  o.total_inscriptos,
            "total_sesiones":    o.total_sesiones,
            "pct_faltas_global": pct_faltas_global,
            "sin_sesiones":      o.total_sesiones == 0,
            "alerta":            _nivel_alerta(pct_faltas_global),
        })

    return {
        "generado_en": datetime.utcnow().isoformat(),
        "filtros": {
            "periodo_id": periodo_id,
            "carrera_id": carrera_id,
        },
        "resumen_global": {
            "total_carreras":         len(carreras_map),
            "total_materias":         len(ofertas),
            "total_alumnos_en_riesgo": len(alumnos_riesgo),
        },
        "carreras": list(carreras_map.values()),
        "alumnos_en_riesgo": [
            {
                "estudiante_id":  a.estudiante_id,
                "nombre":         a.nombre_completo,
                "cedula":         a.cedula_identidad,
                "asignatura":     a.asignatura,
                "carrera":        a.carrera,
                "periodo":        a.periodo,
                "total_sesiones": a.total_sesiones,
                "total_faltas":   a.total_faltas,
                "pct_faltas":     float(a.pct_faltas or 0),
                "alerta":         _nivel_alerta(float(a.pct_faltas or 0)),
            }
            for a in alumnos_riesgo
        ],
    }


# ---------------------------------------------------------------------------
# REPORTE 4 — Materia específica (oferta)
# ---------------------------------------------------------------------------
@router.get("/oferta/{oferta_id}", summary="Reporte de asistencia de una materia específica")
def reporte_oferta(
    oferta_id: int,
    db: Session  = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> dict:
    rol = current_user.get("role_code", "")

    oferta = db.execute(
        text("""
            SELECT
                oa.id,
                a.nombre         AS asignatura,
                a.codigo         AS asignatura_codigo,
                c.nombre         AS carrera,
                pa.nombre        AS periodo,
                ma.nombre        AS modalidad,
                CONCAT(d.nombres, ' ', d.apellidos) AS docente
            FROM sgetecba.ofertas_asignaturas oa
            JOIN sgetecba.asignaturas a             ON a.id = oa.asignatura_id
            JOIN sgetecba.carreras c                ON c.id = oa.carrera_id
            JOIN sgetecba.periodos_academicos pa    ON pa.id = oa.periodo_academico_id
            JOIN sgetecba.modalidades_academicas ma ON ma.id = oa.modalidad_academica_id
            LEFT JOIN sgetecba.asignaciones_docente ad
                ON ad.oferta_asignatura_id = oa.id AND ad.activo = true AND ad.eliminado_en IS NULL
            LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
            WHERE oa.id = :oid AND oa.eliminado_en IS NULL
        """),
        {"oid": oferta_id},
    ).fetchone()

    if not oferta:
        raise HTTPException(status_code=404, detail="Oferta no encontrada.")

    if rol == ROLE_DOCENTE:
        es_suya = db.execute(
            text("""
                SELECT 1 FROM sgetecba.asignaciones_docente ad
                JOIN sgetecba.docentes d ON d.id = ad.docente_id
                WHERE d.usuario_id = :uid
                  AND ad.oferta_asignatura_id = :oid
                  AND ad.activo = true
                  AND ad.eliminado_en IS NULL
            """),
            {"uid": current_user["user_id"], "oid": oferta_id},
        ).fetchone()
        if not es_suya:
            raise HTTPException(status_code=403, detail="No tenés acceso a esta materia.")

    sesiones = db.execute(
        text("""
            SELECT id, fecha_clase, hora_inicio, hora_fin, estado_sesion
            FROM sgetecba.sesiones_asistencia
            WHERE oferta_asignatura_id = :oid
              AND eliminado_en IS NULL
              AND estado_sesion != 'CANCELADA'
            ORDER BY fecha_clase ASC
        """),
        {"oid": oferta_id},
    ).fetchall()

    total_sesiones = len(sesiones)
    # BUG 4 CORREGIDO: sesion_ids se calculaba pero nunca se usaba.
    # Se eliminó la variable muerta para evitar confusión.

    alumnos = db.execute(
        text("""
            SELECT
                e.id              AS estudiante_id,
                e.nombre_completo,
                e.cedula_identidad,
                e.codigo_estudiante,
                i.id              AS inscripcion_id,
                ei.nombre         AS estado_inscripcion,
                COUNT(da.id)      AS total_registros,
                SUM(CASE WHEN ea.cuenta_como_falta    THEN 1 ELSE 0 END) AS total_faltas,
                SUM(CASE WHEN ea.cuenta_como_abandono THEN 1 ELSE 0 END) AS total_abandonos,
                SUM(CASE WHEN ea.codigo = 'PRESENTE'  THEN 1 ELSE 0 END) AS total_presentes,
                SUM(CASE WHEN ea.codigo = 'TARDANZA'  THEN 1 ELSE 0 END) AS total_tardanzas
            FROM sgetecba.inscripciones i
            JOIN sgetecba.estudiantes e ON e.id = i.estudiante_id
            LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
            LEFT JOIN sgetecba.detalle_asistencia da
                ON da.inscripcion_id = i.id AND da.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
            WHERE i.oferta_asignatura_id = :oid AND i.eliminado_en IS NULL
            GROUP BY e.id, e.nombre_completo, e.cedula_identidad, e.codigo_estudiante,
                     i.id, ei.nombre
            ORDER BY e.nombre_completo ASC
        """),
        {"oid": oferta_id},
    ).fetchall()

    alumnos_data: list[dict] = []
    for al in alumnos:
        pct_faltas     = (al.total_faltas    / total_sesiones * 100) if total_sesiones > 0 else 0.0
        pct_asistencia = (al.total_presentes / total_sesiones * 100) if total_sesiones > 0 else 0.0
        alumnos_data.append({
            "estudiante_id":      al.estudiante_id,
            "nombre":             al.nombre_completo,
            "cedula":             al.cedula_identidad,
            "codigo":             al.codigo_estudiante,
            "inscripcion_id":     al.inscripcion_id,
            "estado_inscripcion": al.estado_inscripcion,
            "resumen": {
                "total_sesiones": total_sesiones,
                "presentes":      al.total_presentes  or 0,
                "faltas":         al.total_faltas      or 0,
                "tardanzas":      al.total_tardanzas   or 0,
                "abandonos":      al.total_abandonos   or 0,
                "sin_registro":   total_sesiones - (al.total_registros or 0),
                "pct_asistencia": round(pct_asistencia, 1),
                "pct_faltas":     round(pct_faltas, 1),
                "alerta":         _nivel_alerta(pct_faltas),
            },
        })

    return {
        "generado_en": datetime.utcnow().isoformat(),
        "oferta": {
            "id":                oferta.id,
            "asignatura":        oferta.asignatura,
            "asignatura_codigo": oferta.asignatura_codigo,
            "carrera":           oferta.carrera,
            "periodo":           oferta.periodo,
            "modalidad":         oferta.modalidad,
            "docente":           oferta.docente,
        },
        "sesiones": [
            {
                "id":          s.id,
                "fecha":       str(s.fecha_clase),
                "hora_inicio": str(s.hora_inicio) if s.hora_inicio else None,
                "hora_fin":    str(s.hora_fin)    if s.hora_fin    else None,
                "estado":      s.estado_sesion,
            }
            for s in sesiones
        ],
        "total_sesiones": total_sesiones,
        "total_alumnos":  len(alumnos_data),
        "alumnos": alumnos_data,
    }


# ---------------------------------------------------------------------------
# PLANILLA PDF — Exportar planilla de asistencia de una sesión
# ---------------------------------------------------------------------------
@router.get("/sesion/{sesion_id}/planilla-pdf", summary="Exportar planilla de asistencia en PDF")
def exportar_planilla_pdf(
    sesion_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(get_current_user),
) -> Response:
    pdf_bytes = generar_planilla_sesion(db, sesion_id)
    if not pdf_bytes:
        raise HTTPException(status_code=404, detail="Sesión no encontrada.")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=planilla_sesion_{sesion_id}.pdf"},
    )

# ---------------------------------------------------------------------------
# MALLA CURRICULAR PDF — Por carrera
# ---------------------------------------------------------------------------
@router.get("/malla/{carrera_id}", summary="Exportar malla curricular de una carrera en PDF")
def exportar_malla_pdf(
    carrera_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(get_current_user),
) -> Response:
    carrera = db.execute(
        text("""
            SELECT c.id, c.codigo, c.nombre, c.nombre_oficial, c.duracion,
                   ma.nombre AS modalidad
            FROM sgetecba.carreras c
            LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = c.modalidad_academica_id
            WHERE c.id = :id AND c.eliminado_en IS NULL
        """),
        {"id": carrera_id},
    ).fetchone()

    if not carrera:
        raise HTTPException(status_code=404, detail="Carrera no encontrada.")

    ofertas = db.execute(
        text("""
            SELECT
                na.nombre   AS nivel,
                na.id       AS nivel_id,
                a.codigo    AS asignatura_codigo,
                a.nombre    AS asignatura_nombre,
                pa.nombre   AS periodo,
                pa.actual   AS es_actual
            FROM sgetecba.ofertas_asignaturas oa
            JOIN sgetecba.asignaturas a              ON a.id  = oa.asignatura_id
            JOIN sgetecba.periodos_academicos pa     ON pa.id = oa.periodo_academico_id
            LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
            WHERE oa.carrera_id = :cid
              AND oa.eliminado_en IS NULL
              AND oa.activo = true
              AND pa.actual = true
            ORDER BY na.id NULLS LAST, a.nombre ASC
        """),
        {"cid": carrera_id},
    ).fetchall()

    grupos: dict[str, list] = {}
    for o in ofertas:
        nivel = o.nivel or "Sin nivel"
        if nivel not in grupos:
            grupos[nivel] = []
        grupos[nivel].append(o)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )

    styles = getSampleStyleSheet()
    LIGHT  = rl_colors.HexColor("#fff7f0")

    style_nivel = ParagraphStyle("nivel", parent=styles["Heading2"],
        fontSize=11, textColor=_NARANJA, spaceBefore=12, spaceAfter=4)
    style_footer = ParagraphStyle("footer", parent=styles["Normal"],
        fontSize=8, textColor=rl_colors.HexColor("#94a3b8"))

    PW_MALLA = A4[0] - 4 * cm  # 2 cm margins each side
    periodo_nombre = ofertas[0].periodo if ofertas else "—"

    story = []
    story += encabezado_institucional(PW_MALLA, carrera.nombre_oficial or carrera.nombre)
    story += caja_resumen([
        ("Carrera",        carrera.nombre or "—"),
        ("Código",         carrera.codigo or "—"),
        ("Modalidad",      carrera.modalidad or "—"),
        ("Duración",       str(carrera.duracion) if carrera.duracion else "—"),
        ("Período activo", periodo_nombre),
        ("Total materias", str(len(ofertas))),
    ], PW_MALLA)

    if not grupos:
        story.append(Paragraph("No hay materias ofertadas en el período activo.", styles["Normal"]))
    else:
        for nivel, materias in grupos.items():
            story.append(Paragraph(nivel, style_nivel))
            tabla_data = [["Código", "Asignatura"]]
            for m in materias:
                tabla_data.append([
                    m.asignatura_codigo or "—",
                    m.asignatura_nombre,
                ])
            tabla = Table(tabla_data, colWidths=[3.5*cm, 14.5*cm])
            tabla.setStyle(TableStyle([
                ("BACKGROUND",    (0, 0), (-1, 0),  _NARANJA),
                ("TEXTCOLOR",     (0, 0), (-1, 0),  rl_colors.white),
                ("FONTNAME",      (0, 0), (-1, 0),  "Helvetica-Bold"),
                ("FONTSIZE",      (0, 0), (-1, 0),  9),
                ("FONTSIZE",      (0, 1), (-1, -1), 9),
                ("ROWBACKGROUNDS",(0, 1), (-1, -1), [rl_colors.white, LIGHT]),
                ("GRID",          (0, 0), (-1, -1),  0.4, rl_colors.HexColor("#e2e8f0")),
                ("LEFTPADDING",   (0, 0), (-1, -1),  6),
                ("RIGHTPADDING",  (0, 0), (-1, -1),  6),
                ("TOPPADDING",    (0, 0), (-1, -1),  5),
                ("BOTTOMPADDING", (0, 0), (-1, -1),  5),
                ("VALIGN",        (0, 0), (-1, -1),  "MIDDLE"),
            ]))
            story.append(tabla)
            story.append(Spacer(1, 0.2*cm))

    story.append(Spacer(1, 0.5*cm))
    story.append(Paragraph(
        f"Generado el {date.today().strftime('%d/%m/%Y')} — SGETECBA · Sistema de Gestión Estudiantil TECBA",
        style_footer,
    ))

    doc.build(story)
    buffer.seek(0)
    nombre_archivo = f"malla_{carrera.codigo}_{date.today().isoformat()}.pdf"
    return Response(
        content=buffer.read(),
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename={nombre_archivo}"},
    )

# ---------------------------------------------------------------------------
# MATRICULACIONES PDF — Reporte con filtros
# ---------------------------------------------------------------------------
@router.get("/matriculaciones/pdf", summary="Exportar reporte de matriculaciones en PDF")
def reporte_matriculaciones_pdf(
    search: str | None = Query(default=None),
    carrera_id: int | None = Query(default=None),
    periodo_academico_id: int | None = Query(default=None),
    fecha_desde: str | None = Query(default=None),
    fecha_hasta: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(get_current_user),
) -> Response:
    extra = ""
    params: dict = {}

    if search:
        extra += """ AND (
            LOWER(e.nombre_completo) LIKE LOWER(:search_pat)
            OR e.cedula_identidad LIKE :search_pat
            OR LOWER(asig.nombre) LIKE LOWER(:search_pat)
        )"""
        params["search_pat"] = f"%{search}%"
    if carrera_id == -1:
        extra += " AND oa.carrera_id IS NULL"
    elif carrera_id is not None:
        extra += " AND oa.carrera_id = :carrera_id"
        params["carrera_id"] = carrera_id
    if periodo_academico_id is not None:
        extra += " AND oa.periodo_academico_id = :periodo_academico_id"
        params["periodo_academico_id"] = periodo_academico_id
    if fecha_desde:
        extra += " AND i.fecha_inscripcion >= :fecha_desde"
        params["fecha_desde"] = fecha_desde
    if fecha_hasta:
        extra += " AND i.fecha_inscripcion <= :fecha_hasta"
        params["fecha_hasta"] = fecha_hasta

    rows = db.execute(
        text(f"{_SELECT_MATRICULACION}{extra} ORDER BY i.fecha_inscripcion DESC, i.id DESC LIMIT 2000"),
        params,
    ).mappings().all()

    LIGHT  = rl_colors.HexColor("#fff7f0")
    styles = getSampleStyleSheet()

    style_footer = ParagraphStyle("footer", parent=styles["Normal"],
        fontSize=8, textColor=rl_colors.HexColor("#94a3b8"))

    PW_MAT = landscape(A4)[0] - 3 * cm

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4),
        leftMargin=1.5*cm, rightMargin=1.5*cm,
        topMargin=1.5*cm, bottomMargin=1.5*cm,
    )

    story = []
    story += encabezado_institucional(PW_MAT, "Reporte de Matriculaciones")
    story += caja_resumen([
        ("Total inscripciones", str(len(rows))),
        ("Búsqueda",            search or "—"),
        ("Desde",               fecha_desde or "—"),
        ("Hasta",               fecha_hasta or "—"),
    ], PW_MAT)

    tabla_data = [["Fecha", "Estudiante", "Asignatura", "Carrera", "Período", "Estado"]]
    for r in rows:
        tabla_data.append([
            str(r["fecha_registro"])[:10] if r["fecha_registro"] else "—",
            r["estudiante_nombre"] or "—",
            r["asignatura_nombre"] or "—",
            r["carrera_nombre"]    or "—",
            r["periodo"]           or "—",
            r["estado_inscripcion_nombre"] or "—",
        ])

    col_widths = [2.2*cm, 5.5*cm, 5.5*cm, 4.5*cm, 4.0*cm, 2.8*cm]
    tabla = Table(tabla_data, colWidths=col_widths, repeatRows=1)
    tabla.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0),  _NARANJA),
        ("TEXTCOLOR",     (0, 0), (-1, 0),  rl_colors.white),
        ("FONTNAME",      (0, 0), (-1, 0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, -1), 8),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [rl_colors.white, LIGHT]),
        ("GRID",          (0, 0), (-1, -1), 0.3, rl_colors.HexColor("#e2e8f0")),
        ("LEFTPADDING",   (0, 0), (-1, -1), 5),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 5),
        ("TOPPADDING",    (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(tabla)
    story.append(Spacer(1, 0.4*cm))
    story.append(Paragraph(
        f"Generado el {date.today().strftime('%d/%m/%Y')} — SGETECBA · Sistema de Gestión Estudiantil TECBA",
        style_footer,
    ))

    doc.build(story)
    buffer.seek(0)
    return Response(
        content=buffer.read(),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=reporte_matriculaciones.pdf"},
    )


# ---------------------------------------------------------------------------
# REPORTE — Padrón de estudiantes (lista con filtros)
# ---------------------------------------------------------------------------
@router.get("/estudiantes/padron", summary="Padrón de estudiantes en PDF")
def reporte_padron_estudiantes(
    search: str | None = Query(default=None),
    estado_estudiante_id: int | None = Query(default=None),
    genero_id: int | None = Query(default=None),
    activo: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> Response:
    params: dict = {}
    filters = ["e.eliminado_en IS NULL"]
    if search:
        params["search"] = f"%{search.strip()}%"
        filters.append("(COALESCE(e.nombre_completo,'') ILIKE :search OR COALESCE(e.cedula_identidad,'') ILIKE :search)")
    if estado_estudiante_id is not None:
        filters.append("e.estado_estudiante_id = :estado_estudiante_id")
        params["estado_estudiante_id"] = estado_estudiante_id
    if genero_id is not None:
        filters.append("e.genero_id = :genero_id")
        params["genero_id"] = genero_id
    if activo is not None:
        filters.append("e.activo = :activo")
        params["activo"] = activo

    where_sql = " AND ".join(filters)
    rows = db.execute(
        text(f"""
            SELECT e.cedula_identidad, e.nombre_completo,
                   ee.nombre AS estado, g.nombre AS genero,
                   e.phone AS telefono, e.correo, e.activo
            FROM sgetecba.estudiantes e
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            LEFT JOIN sgetecba.generos g ON g.id = e.genero_id
            WHERE {where_sql}
            ORDER BY e.nombre_completo ASC
        """),
        params,
    ).mappings().all()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4,
        leftMargin=1.5*cm, rightMargin=1.5*cm, topMargin=2*cm, bottomMargin=1.5*cm)
    styles = getSampleStyleSheet()

    PW_PAD = A4[0] - 3 * cm  # 1.5 cm margins each side
    filtro_activo = "Activos" if activo is True else ("Inactivos" if activo is False else "Todos")
    story = []

    story += encabezado_institucional(PW_PAD, "Padrón de Estudiantes")
    story += caja_resumen([
        ("Total estudiantes", str(len(rows))),
        ("Búsqueda",          search or "—"),
        ("Estado",            filtro_activo),
        ("Fecha",             date.today().strftime("%d/%m/%Y")),
    ], PW_PAD)

    headers = ["CI", "Nombre completo", "Estado", "Género", "Teléfono", "Correo"]
    table_data = [headers] + [
        [
            r["cedula_identidad"] or "—",
            r["nombre_completo"] or "",
            r["estado"] or "—",
            r["genero"] or "—",
            r["telefono"] or "—",
            r["correo"] or "—",
        ]
        for r in rows
    ]

    col_widths = [2.5*cm, 6*cm, 3*cm, 2.5*cm, 2.5*cm, 4.5*cm]
    tabla = Table(table_data, colWidths=col_widths, repeatRows=1)
    tabla.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0), _NARANJA),
        ("TEXTCOLOR",     (0, 0), (-1, 0), rl_colors.white),
        ("FONTNAME",      (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, 0), 8),
        ("FONTSIZE",      (0, 1), (-1, -1), 8),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [rl_colors.white, rl_colors.HexColor("#f8fafc")]),
        ("GRID",          (0, 0), (-1, -1), 0.3, rl_colors.HexColor("#e2e8f0")),
        ("LEFTPADDING",   (0, 0), (-1, -1), 4),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 4),
        ("TOPPADDING",    (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(tabla)
    story.append(Spacer(1, 0.4*cm))
    story.append(Paragraph(
        f"Generado el {date.today().strftime('%d/%m/%Y')} — SGETECBA · Sistema de Gestión Estudiantil TECBA",
        styles["Normal"],
    ))
    doc.build(story)
    buffer.seek(0)
    return Response(
        content=buffer.read(),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=padron_estudiantes.pdf"},
    )


# ---------------------------------------------------------------------------
# HORARIO DE CLASES PDF — Matriz visual de horarios por carrera y semestre
# ---------------------------------------------------------------------------
@router.get("/horario-clases-pdf", summary="Reporte oficial de Horario de Clases en PDF")
def reporte_horario_clases_pdf(
    periodo_id: int = Query(..., description="ID del período académico"),
    carrera_id: int = Query(..., description="ID de la carrera"),
    nivel_id: int | None = Query(default=None, description="ID del nivel/semestre (opcional)"),
    turno_id: int | None = Query(default=None, description="ID del turno (opcional)"),
    grupo_id: int | None = Query(default=None, description="ID del grupo (opcional)"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*HORARIO_CLASES_READ_ROLES)),
) -> Response:
    pdf_bytes = generar_pdf_horario_clases(
        db=db,
        periodo_id=periodo_id,
        carrera_id=carrera_id,
        nivel_id=nivel_id,
        turno_id=turno_id,
        grupo_id=grupo_id,
    )
    if not pdf_bytes:
        raise HTTPException(
            status_code=404,
            detail="No se encontraron horarios planificados para los filtros seleccionados."
        )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="Horario_Clases.pdf"'},
    )


# ---------------------------------------------------------------------------
# REPORTES GERENCIALES — resúmenes por facultad / carrera / modalidad
# ---------------------------------------------------------------------------

@router.get("/gerencial/facultades", summary="Resumen gerencial por facultad")
def gerencial_facultades(
    _: dict = Depends(require_roles(*GERENCIAL_READ_ROLES)),
) -> list[dict]:
    # Tabla facultades eliminada en rediseno de Santi (2026-06-18).
    # Usar /gerencial/modalidades como reemplazo.
    return []


@router.get("/gerencial/carreras", summary="Resumen gerencial por carrera")
def gerencial_carreras(
    modalidad_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*GERENCIAL_READ_ROLES)),
) -> list[dict]:
    filtros = ["c.eliminado_en IS NULL"]
    params: dict = {}
    if modalidad_id:
        filtros.append("c.modalidad_academica_id = :modalidad_id")
        params["modalidad_id"] = modalidad_id
    where = " AND ".join(filtros)

    rows = db.execute(text(f"""
        SELECT
            c.id,
            c.codigo,
            c.nombre,
            c.activo,
            c.duracion,
            c.modalidad_academica_id,
            ma.nombre       AS modalidad_nombre,
            COUNT(DISTINCT oa.id) FILTER (WHERE oa.eliminado_en IS NULL AND oa.activo = true)
                AS total_ofertas,
            COUNT(DISTINCT i.estudiante_id) FILTER (WHERE i.eliminado_en IS NULL)
                AS total_estudiantes,
            COUNT(i.id) FILTER (WHERE i.eliminado_en IS NULL)
                AS total_inscripciones
        FROM sgetecba.carreras c
        LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = c.modalidad_academica_id
        LEFT JOIN sgetecba.ofertas_asignaturas oa ON oa.carrera_id = c.id AND oa.eliminado_en IS NULL
        LEFT JOIN sgetecba.inscripciones i ON i.oferta_asignatura_id = oa.id
        WHERE {where}
        GROUP BY c.id, c.codigo, c.nombre, c.activo, c.duracion,
                 c.modalidad_academica_id, ma.nombre
        ORDER BY ma.nombre NULLS LAST, c.nombre
    """), params).mappings().all()
    return [dict(r) for r in rows]


@router.get("/gerencial/modalidades", summary="Resumen gerencial por modalidad académica")
def gerencial_modalidades(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*GERENCIAL_READ_ROLES)),
) -> list[dict]:
    rows = db.execute(text("""
        SELECT
            ma.id,
            ma.nombre,
            COUNT(DISTINCT c.id) FILTER (WHERE c.eliminado_en IS NULL AND c.activo = true)
                AS total_carreras,
            COUNT(DISTINCT oa.id) FILTER (WHERE oa.eliminado_en IS NULL AND oa.activo = true)
                AS total_ofertas,
            COUNT(DISTINCT i.estudiante_id) FILTER (WHERE i.eliminado_en IS NULL)
                AS total_estudiantes,
            COUNT(i.id) FILTER (WHERE i.eliminado_en IS NULL)
                AS total_inscripciones
        FROM sgetecba.modalidades_academicas ma
        LEFT JOIN sgetecba.carreras c ON c.modalidad_academica_id = ma.id AND c.eliminado_en IS NULL
        LEFT JOIN sgetecba.ofertas_asignaturas oa ON oa.modalidad_academica_id = ma.id AND oa.eliminado_en IS NULL
        LEFT JOIN sgetecba.inscripciones i ON i.oferta_asignatura_id = oa.id
        GROUP BY ma.id, ma.nombre
        ORDER BY ma.nombre
    """)).mappings().all()
    return [dict(r) for r in rows]
