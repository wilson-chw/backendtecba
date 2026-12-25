# D:\work Mio\izi\sgetecba\backend\app\api\v1\routes\reportes.py

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import text
from sqlalchemy.orm import Session

import io


from app.core.deps import get_current_user, get_db, require_roles
from app.core.roles import (
    ROLE_DOCENTE,
    ROLE_ADMIN,
    ROLE_DIRECCION,
    ACADEMIC_READ_ROLES,
    GERENCIAL_READ_ROLES,
    HORARIO_CLASES_READ_ROLES,
)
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
# REPORTE — Asistencias Institucional en PDF
# ---------------------------------------------------------------------------
@router.get("/asistencias/pdf", summary="Exportar reporte institucional de asistencias en PDF")
def reporte_asistencias_pdf(
    periodo_id: int | None = Query(default=None),
    carrera_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*GERENCIAL_READ_ROLES)),
) -> Response:
    """Genera un PDF institucional consolidado con resumen de asistencia y alumnos en riesgo."""
    from app.services.pdf_utils import NARANJA as _NARANJA, caja_resumen, encabezado_institucional
    from reportlab.lib import colors as rl_colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    params: dict = {}
    filtro_periodo = ""
    filtro_carrera = ""

    periodo_txt = "Todos los períodos"
    carrera_txt = "Todas las carreras"

    if periodo_id:
        filtro_periodo = "AND oa.periodo_academico_id = :periodo_id"
        params["periodo_id"] = periodo_id
        p_row = db.execute(text("SELECT nombre FROM sgetecba.periodos_academicos WHERE id = :pid"), {"pid": periodo_id}).fetchone()
        if p_row:
            periodo_txt = p_row[0]

    if carrera_id:
        filtro_carrera = "AND oa.carrera_id = :carrera_id"
        params["carrera_id"] = carrera_id
        c_row = db.execute(text("SELECT nombre FROM sgetecba.carreras WHERE id = :cid"), {"cid": carrera_id}).fetchone()
        if c_row:
            carrera_txt = c_row[0]

    # Ofertas / Materias
    ofertas = db.execute(
        text(f"""
            SELECT
                oa.id AS oferta_id,
                a.nombre AS asignatura,
                a.codigo AS asignatura_codigo,
                c.nombre AS carrera,
                pa.nombre AS periodo,
                COUNT(DISTINCT i.id) AS total_inscriptos,
                COUNT(DISTINCT sa.id) AS total_sesiones,
                COUNT(da.id) AS total_registros,
                SUM(CASE WHEN ea.cuenta_como_falta THEN 1 ELSE 0 END) AS total_faltas
            FROM sgetecba.ofertas_asignaturas oa
            JOIN sgetecba.asignaturas a           ON a.id = oa.asignatura_id
            JOIN sgetecba.carreras c              ON c.id = oa.carrera_id
            JOIN sgetecba.periodos_academicos pa  ON pa.id = oa.periodo_academico_id
            LEFT JOIN sgetecba.inscripciones i
                ON i.oferta_asignatura_id = oa.id AND i.eliminado_en IS NULL
            LEFT JOIN sgetecba.sesiones_asistencia sa
                ON sa.oferta_asignatura_id = oa.id
                AND sa.estado_sesion != 'CANCELADA'
                AND sa.eliminado_en IS NULL
            LEFT JOIN sgetecba.detalle_asistencia da
                ON da.sesion_asistencia_id = sa.id AND da.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_asistencia ea
                ON ea.id = da.estado_asistencia_id
            WHERE oa.eliminado_en IS NULL AND oa.activo = true
            {filtro_periodo}
            {filtro_carrera}
            GROUP BY oa.id, a.nombre, a.codigo, c.nombre, pa.nombre
            ORDER BY c.nombre ASC, a.nombre ASC
        """),
        params,
    ).fetchall()

    # Alumnos en riesgo (> 30% faltas)
    alumnos_riesgo = db.execute(
        text(f"""
            SELECT
                e.nombre_completo,
                e.cedula_identidad,
                a.nombre AS asignatura,
                c.nombre AS carrera,
                pa.nombre AS periodo,
                COUNT(da.id) AS total_sesiones,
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
            GROUP BY e.id, e.nombre_completo, e.cedula_identidad, a.nombre, c.nombre, pa.nombre
            HAVING COUNT(da.id) > 0
               AND (SUM(CASE WHEN ea.cuenta_como_falta THEN 1 ELSE 0 END)::float
                    / NULLIF(COUNT(da.id), 0) * 100) > :umbral
            ORDER BY pct_faltas DESC
            LIMIT 200
        """),
        {**params, "umbral": UMBRAL_OBSERVACION},
    ).fetchall()

    styles = getSampleStyleSheet()
    style_sec = ParagraphStyle(
        "SecTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=11,
        textColor=_AZUL_INSTITUCIONAL,
        spaceBefore=10,
        spaceAfter=5,
    )
    style_footer = ParagraphStyle(
        "Footer",
        parent=styles["Normal"],
        fontSize=8,
        textColor=rl_colors.HexColor("#94a3b8"),
    )

    PW = landscape(A4)[0] - 3 * cm
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
    )

    story = []
    story += encabezado_institucional(PW, "Reporte Institucional de Asistencias")
    story += caja_resumen([
        ("Carrera", carrera_txt),
        ("Período Académico", periodo_txt),
        ("Total Materias", str(len(ofertas))),
        ("Alumnos en Riesgo (>30% faltas)", str(len(alumnos_riesgo))),
    ], PW)

    # 1. Alumnos en Riesgo
    story.append(Paragraph("1. Estudiantes en Riesgo por Inasistencia Crítica (> 30% Faltas)", style_sec))
    if alumnos_riesgo:
        data_riesgo = [["Estudiante", "C.I.", "Asignatura", "Carrera", "Período", "Sesiones", "Faltas", "% Faltas"]]
        for al in alumnos_riesgo:
            data_riesgo.append([
                al.nombre_completo or "—",
                al.cedula_identidad or "—",
                al.asignatura or "—",
                al.carrera or "—",
                al.periodo or "—",
                str(al.total_sesiones or 0),
                str(al.total_faltas or 0),
                f"{float(al.pct_faltas or 0):.1f}%",
            ])
        col_w_r = [5.5*cm, 2.5*cm, 5.0*cm, 4.5*cm, 3.5*cm, 1.8*cm, 1.8*cm, 2.1*cm]
        t_riesgo = Table(data_riesgo, colWidths=col_w_r, repeatRows=1)
        t_riesgo.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), rl_colors.HexColor("#dc2626")),
            ("TEXTCOLOR", (0, 0), (-1, 0), rl_colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [rl_colors.white, rl_colors.HexColor("#fef2f2")]),
            ("GRID", (0, 0), (-1, -1), 0.3, rl_colors.HexColor("#fecaca")),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("ALIGN", (5, 0), (-1, -1), "CENTER"),
        ]))
        story.append(t_riesgo)
    else:
        story.append(Paragraph("No se registraron estudiantes en estado de alerta o inasistencia crítica para los filtros seleccionados.", styles["Normal"]))

    story.append(Spacer(1, 0.4 * cm))

    # 2. Resumen por Materia
    story.append(Paragraph("2. Resumen de Asistencia por Materia Ofertada", style_sec))
    if ofertas:
        data_materias = [["Código", "Asignatura", "Carrera", "Período", "Inscritos", "Sesiones", "Reg. Asist.", "% Inasistencia"]]
        for o in ofertas:
            t_reg = o.total_registros or 0
            t_fal = o.total_faltas or 0
            pct_fal = (t_fal / t_reg * 100) if t_reg > 0 else 0.0
            data_materias.append([
                o.asignatura_codigo or "—",
                o.asignatura or "—",
                o.carrera or "—",
                o.periodo or "—",
                str(o.total_inscriptos or 0),
                str(o.total_sesiones or 0),
                str(t_reg),
                f"{pct_fal:.1f}%",
            ])
        col_w_m = [2.2*cm, 5.8*cm, 5.2*cm, 4.0*cm, 2.2*cm, 2.2*cm, 2.5*cm, 2.6*cm]
        t_mat = Table(data_materias, colWidths=col_w_m, repeatRows=1)
        t_mat.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), _NARANJA),
            ("TEXTCOLOR", (0, 0), (-1, 0), rl_colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [rl_colors.white, rl_colors.HexColor("#fff7f0")]),
            ("GRID", (0, 0), (-1, -1), 0.3, rl_colors.HexColor("#fed7aa")),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("ALIGN", (4, 0), (-1, -1), "CENTER"),
        ]))
        story.append(t_mat)

    story.append(Spacer(1, 0.4 * cm))
    story.append(Paragraph(
        f"Generado el {date.today().strftime('%d/%m/%Y')} — SGETECBA · Sistema de Gestión Estudiantil TECBA",
        style_footer,
    ))

    doc.build(story)
    buffer.seek(0)
    return Response(
        content=buffer.read(),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=reporte_asistencias_institucional.pdf"},
    )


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
    from app.services.planilla_pdf import generar_planilla_sesion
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
    from app.services.pdf_utils import NARANJA as _NARANJA, caja_resumen, encabezado_institucional
    from reportlab.lib import colors as rl_colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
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
    from app.services.pdf_utils import NARANJA as _NARANJA, caja_resumen, encabezado_institucional
    from reportlab.lib import colors as rl_colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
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
    ci_duplicado: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> Response:
    from app.services.pdf_utils import NARANJA as _NARANJA, caja_resumen, encabezado_institucional
    from reportlab.lib import colors as rl_colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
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
    if ci_duplicado is True:
        filters.append("""(
            e.cedula_identidad IN (
                SELECT cedula_identidad
                FROM sgetecba.estudiantes
                WHERE cedula_identidad IS NOT NULL AND TRIM(cedula_identidad) <> '' AND eliminado_en IS NULL
                GROUP BY cedula_identidad
                HAVING COUNT(*) > 1
            )
        )""")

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
    from app.services.horario_clases_pdf import generar_pdf_horario_clases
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


# ===========================================================================
# DASHBOARD ACADÉMICO — ENDPOINTS & SERVICIOS
# ===========================================================================

def _parse_dashboard_filters(
    modalidad_id: int | None,
    periodo_id: int | None,
    carrera_id: int | None = None,
    search: str | None = None,
    periodo_ids: list[int] | None = None,
    carrera_ids: list[int] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Construye las cláusulas WHERE y parámetros seguros para el Dashboard Académico."""
    clauses = ["m.eliminado_en IS NULL", "m.activo = true"]
    params: dict[str, Any] = {}

    if periodo_ids is not None:
        valid_periodo_ids = list(dict.fromkeys(pid for pid in periodo_ids if pid > 0))
        if valid_periodo_ids:
            placeholders = []
            for index, pid in enumerate(valid_periodo_ids):
                key = f"periodo_id_{index}"
                placeholders.append(f":{key}")
                params[key] = pid
            clauses.append(f"m.periodo_academico_id IN ({', '.join(placeholders)})")
        else:
            clauses.append("1 = 0")
    elif periodo_id and periodo_id > 0:
        clauses.append("m.periodo_academico_id = :periodo_id")
        params["periodo_id"] = periodo_id
    elif modalidad_id and modalidad_id > 0:
        clauses.append("pa.modalidad_academica_id = :modalidad_id")
        params["modalidad_id"] = modalidad_id

    if carrera_ids is not None:
        valid_carrera_ids = list(dict.fromkeys(cid for cid in carrera_ids if cid > 0))
        if valid_carrera_ids:
            placeholders = []
            for index, cid in enumerate(valid_carrera_ids):
                key = f"carrera_id_{index}"
                placeholders.append(f":{key}")
                params[key] = cid
            clauses.append(f"m.carrera_id IN ({', '.join(placeholders)})")
        else:
            clauses.append("1 = 0")
    elif carrera_id and carrera_id > 0:
        clauses.append("m.carrera_id = :carrera_id")
        params["carrera_id"] = carrera_id

    if search and search.strip():
        clauses.append("""(
            LOWER(e.nombre_completo) LIKE LOWER(:search_term)
            OR LOWER(COALESCE(e.codigo_estudiante, '')) LIKE LOWER(:search_term)
            OR LOWER(COALESCE(e.cedula_identidad, '')) LIKE LOWER(:search_term)
        )""")
        params["search_term"] = f"%{search.strip()}%"

    where_sql = " AND ".join(clauses)
    return where_sql, params


@router.get("/dashboard-academico/filtros", summary="Catálogos de filtros para el Dashboard Académico")
def dashboard_academico_filtros(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*GERENCIAL_READ_ROLES)),
) -> dict[str, Any]:
    """Retorna las modalidades académicas, períodos y carreras disponibles."""
    modalidades = db.execute(text("""
        SELECT id, codigo, nombre
        FROM sgetecba.modalidades_academicas
        WHERE activo = true
        ORDER BY id ASC
    """)).mappings().all()

    periodos = db.execute(text("""
        SELECT pa.id, pa.codigo, pa.nombre, pa.modalidad_academica_id, pa.actual,
               COALESCE(pa.activo, true) AS activo,
               ma.nombre AS modalidad_nombre
        FROM sgetecba.periodos_academicos pa
        LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = pa.modalidad_academica_id
        WHERE pa.eliminado_en IS NULL
        ORDER BY pa.activo DESC, pa.fecha_inicio DESC NULLS LAST, pa.id DESC
    """)).mappings().all()

    carreras = db.execute(text("""
        SELECT id, codigo, nombre
        FROM sgetecba.carreras
        WHERE activo = true AND eliminado_en IS NULL
        ORDER BY nombre ASC
    """)).mappings().all()

    return {
        "modalidades": [dict(m) for m in modalidades],
        "periodos": [dict(p) for p in periodos],
        "carreras": [dict(c) for c in carreras],
    }


@router.get("/dashboard-academico/resumen", summary="KPIs y datos de gráficos del Dashboard Académico")
def dashboard_academico_resumen(
    modalidad_id: int | None = Query(default=None),
    periodo_id: int | None = Query(default=None),
    periodo_ids: list[int] | None = Query(default=None),
    carrera_id: int | None = Query(default=None),
    carrera_ids: list[int] | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*GERENCIAL_READ_ROLES)),
) -> dict[str, Any]:
    """Calcula los 4 KPIs principales, gráficos por carrera, distribución de estados y evolución."""
    where_sql, params = _parse_dashboard_filters(
        modalidad_id, periodo_id, carrera_id, periodo_ids=periodo_ids, carrera_ids=carrera_ids
    )

    # 1. Total inscritos únicos y total carreras con estudiantes
    q_kpis = f"""
        SELECT
            COUNT(DISTINCT m.estudiante_id) AS total_inscritos,
            COUNT(DISTINCT m.carrera_id)    AS total_carreras
        FROM sgetecba.matriculaciones m
        JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
        WHERE {where_sql}
    """
    row_kpi = db.execute(text(q_kpis), params).mappings().first()
    total_inscritos = int(row_kpi["total_inscritos"] or 0) if row_kpi else 0
    carreras_con_estudiantes = int(row_kpi["total_carreras"] or 0) if row_kpi else 0

    # 2. Total abandonos institucionales
    q_abandonos = f"""
        SELECT COUNT(DISTINCT ae.estudiante_id) AS total_abandonos
        FROM sgetecba.abandonos_estudiantes ae
        JOIN sgetecba.matriculaciones m ON m.estudiante_id = ae.estudiante_id
        JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
        WHERE ae.eliminado_en IS NULL
          AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
          AND {where_sql}
    """
    row_aband = db.execute(text(q_abandonos), params).mappings().first()
    total_abandonos = int(row_aband["total_abandonos"] or 0) if row_aband else 0

    # 3. Activos al cierre:
    q_activos = f"""
        SELECT COUNT(DISTINCT m.estudiante_id) AS activos_al_cierre
        FROM sgetecba.matriculaciones m
        JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
        JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
        LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        WHERE {where_sql}
          AND COALESCE(ee.codigo, '') NOT IN ('ABANDONO', 'INACTIVO', 'SUSPENDIDO')
          AND NOT EXISTS (
              SELECT 1 FROM sgetecba.abandonos_estudiantes ae
              WHERE ae.estudiante_id = m.estudiante_id
                AND ae.eliminado_en IS NULL
                AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
          )
    """
    row_activos = db.execute(text(q_activos), params).mappings().first()
    activos_al_cierre = int(row_activos["activos_al_cierre"] or 0) if row_activos else 0

    # Variación respecto al periodo anterior
    variacion_pct: float | None = None
    desc_variacion = "Todos los períodos considerados"
    periodo_para_variacion = periodo_id
    if periodo_ids is not None:
        valid_periodo_ids = list(dict.fromkeys(pid for pid in periodo_ids if pid > 0))
        periodo_para_variacion = valid_periodo_ids[0] if len(valid_periodo_ids) == 1 else None
    if periodo_para_variacion and periodo_para_variacion > 0:
        curr_per = db.execute(
            text("SELECT id, modalidad_academica_id, fecha_inicio FROM sgetecba.periodos_academicos WHERE id = :pid"),
            {"pid": periodo_para_variacion},
        ).mappings().first()
        if curr_per:
            ant_per = db.execute(
                text("""
                    SELECT id, nombre
                    FROM sgetecba.periodos_academicos
                    WHERE modalidad_academica_id = :mid
                      AND id != :curr_id
                      AND activo = true AND eliminado_en IS NULL
                    ORDER BY id DESC
                    LIMIT 1
                """),
                {"mid": curr_per["modalidad_academica_id"], "curr_id": periodo_para_variacion},
            ).mappings().first()
            if ant_per:
                prev_insc = db.execute(
                    text("""
                        SELECT COUNT(DISTINCT estudiante_id)
                        FROM sgetecba.matriculaciones
                        WHERE periodo_academico_id = :prev_id
                          AND eliminado_en IS NULL AND activo = true
                    """),
                    {"prev_id": ant_per["id"]},
                ).scalar() or 0
                if prev_insc > 0:
                    variacion_pct = round(((total_inscritos - prev_insc) / prev_insc) * 100, 1)
                    desc_variacion = f"vs período anterior ({ant_per['nombre']})"
                else:
                    desc_variacion = f"Período anterior ({ant_per['nombre']}) sin matrículas"
            else:
                desc_variacion = "Primer período registrado de esta modalidad"

    # 4. Gráfico 1: Estudiantes por carrera
    q_carreras = f"""
        SELECT
            c.id     AS carrera_id,
            c.nombre AS carrera_nombre,
            COUNT(DISTINCT m.estudiante_id) AS total_estudiantes
        FROM sgetecba.carreras c
        JOIN sgetecba.matriculaciones m ON m.carrera_id = c.id
        JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
        WHERE c.eliminado_en IS NULL AND {where_sql}
        GROUP BY c.id, c.nombre
        ORDER BY total_estudiantes DESC, c.nombre ASC
    """
    carreras_data = [
        {
            "carrera_id": r["carrera_id"],
            "carrera_nombre": r["carrera_nombre"],
            "total_estudiantes": int(r["total_estudiantes"]),
        }
        for r in db.execute(text(q_carreras), params).mappings().all()
    ]

    # 5. Gráfico 2: Distribución del estado académico
    pct_activos = round((activos_al_cierre / total_inscritos) * 100, 1) if total_inscritos > 0 else 0.0
    pct_abandonos = round((total_abandonos / total_inscritos) * 100, 1) if total_inscritos > 0 else 0.0
    distribucion_estado = [
        {"estado": "Activos al cierre", "cantidad": activos_al_cierre, "porcentaje": pct_activos, "color": "#1E3A5F"},
        {"estado": "Abandonos institucionales", "cantidad": total_abandonos, "porcentaje": pct_abandonos, "color": "#EF4444"},
    ]
    otros_cantidad = max(total_inscritos - (activos_al_cierre + total_abandonos), 0)
    if otros_cantidad > 0:
        pct_otros = round((otros_cantidad / total_inscritos) * 100, 1)
        distribucion_estado.append({"estado": "En transición / Licencia", "cantidad": otros_cantidad, "porcentaje": pct_otros, "color": "#EAB308"})

    # 6. Gráfico 3: Evolución académica entre periodos
    q_per_evo = """
        SELECT pa.id, pa.nombre, pa.codigo, ma.nombre AS modalidad_nombre
        FROM sgetecba.periodos_academicos pa
        LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = pa.modalidad_academica_id
        WHERE pa.eliminado_en IS NULL
    """
    p_evo_params: dict[str, Any] = {}
    if modalidad_id and modalidad_id > 0:
        q_per_evo += " AND pa.modalidad_academica_id = :mid"
        p_evo_params["mid"] = modalidad_id
    q_per_evo += " ORDER BY pa.fecha_inicio ASC NULLS LAST, pa.id ASC"

    periodos_evo = db.execute(text(q_per_evo), p_evo_params).mappings().all()
    evolucion_data = []
    for p in periodos_evo:
        pid = p["id"]
        insc = db.execute(
            text("SELECT COUNT(DISTINCT estudiante_id) FROM sgetecba.matriculaciones WHERE periodo_academico_id = :pid AND eliminado_en IS NULL AND activo = true"),
            {"pid": pid},
        ).scalar() or 0
        aband = db.execute(
            text("""
                SELECT COUNT(DISTINCT ae.estudiante_id)
                FROM sgetecba.abandonos_estudiantes ae
                JOIN sgetecba.matriculaciones m ON m.estudiante_id = ae.estudiante_id
                WHERE m.periodo_academico_id = :pid
                  AND ae.eliminado_en IS NULL
                  AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
            """),
            {"pid": pid},
        ).scalar() or 0
        act = max(insc - aband, 0)
        evolucion_data.append({
            "periodo_id": pid,
            "periodo_nombre": p["nombre"],
            "periodo_codigo": p["codigo"],
            "modalidad": p["modalidad_nombre"],
            "matriculados": insc,
            "abandonos": aband,
            "activos": act,
        })

    return {
        "generado_en": datetime.utcnow().isoformat(),
        "kpis": {
            "total_inscritos": total_inscritos,
            "total_abandonos": total_abandonos,
            "activos_al_cierre": activos_al_cierre,
            "carreras_con_estudiantes": carreras_con_estudiantes,
            "variacion_inscritos_pct": variacion_pct,
            "descripcion_variacion": desc_variacion,
        },
        "estudiantes_por_carrera": carreras_data,
        "distribucion_estado": distribucion_estado,
        "evolucion": evolucion_data,
    }


@router.get("/dashboard-academico/comparativa-periodo", summary="Nómina y métricas de carreras por período para comparativa")
def dashboard_academico_comparativa_periodo(
    periodo_id: int | None = Query(default=None),
    periodo_ids: list[int] | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*GERENCIAL_READ_ROLES)),
) -> dict[str, Any]:
    """Retorna las carreras con estudiantes matriculados, regulares, becados, activos, abandonos y congelados para un período específico."""
    filtro_periodo = ""
    params: dict[str, Any] = {}
    if periodo_ids is not None:
        valid_periodo_ids = list(dict.fromkeys(pid for pid in periodo_ids if pid > 0))
        if valid_periodo_ids:
            placeholders = []
            for index, pid in enumerate(valid_periodo_ids):
                key = f"periodo_id_{index}"
                placeholders.append(f":{key}")
                params[key] = pid
            filtro_periodo = f"AND m.periodo_academico_id IN ({', '.join(placeholders)})"
        else:
            filtro_periodo = "AND 1 = 0"
    elif periodo_id and periodo_id > 0:
        filtro_periodo = "AND m.periodo_academico_id = :periodo_id"
        params["periodo_id"] = periodo_id

    q = f"""
        SELECT 
            c.id AS carrera_id,
            c.nombre AS carrera_nombre,
            COUNT(DISTINCT m.estudiante_id) AS total_estudiantes,
            COUNT(DISTINCT CASE
                WHEN ae.id IS NOT NULL
                  OR UPPER(COALESCE(ee.codigo, '')) = 'ABANDONO'
                  OR e.estado_estudiante_id = 4
                THEN m.estudiante_id
            END) AS abandonos,
            COUNT(DISTINCT CASE
                WHEN (UPPER(COALESCE(ee.codigo, '')) = 'CONGELADO' OR e.estado_estudiante_id = 14)
                  AND ae.id IS NULL
                THEN m.estudiante_id
            END) AS congelados,
            COUNT(DISTINCT CASE
                WHEN b.id IS NOT NULL
                  AND ae.id IS NULL
                  AND COALESCE(ee.codigo, '') NOT IN ('ABANDONO', 'CONGELADO', 'SUSPENDIDO', 'INACTIVO', 'LICENCIA')
                THEN m.estudiante_id
            END) AS becados,
            COUNT(DISTINCT CASE
                WHEN b.id IS NULL
                  AND ae.id IS NULL
                  AND COALESCE(ee.codigo, '') NOT IN ('ABANDONO', 'CONGELADO', 'SUSPENDIDO', 'INACTIVO', 'LICENCIA')
                THEN m.estudiante_id
            END) AS regulares
        FROM sgetecba.matriculaciones m
        JOIN sgetecba.carreras c ON c.id = m.carrera_id AND c.eliminado_en IS NULL
        JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
        LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        LEFT JOIN sgetecba.abandonos_estudiantes ae
               ON ae.estudiante_id = m.estudiante_id
              AND ae.eliminado_en IS NULL
              AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
        LEFT JOIN sgetecba.becas_estudiante b
               ON b.estudiante_id = m.estudiante_id
              AND b.activo = true
              AND b.eliminado_en IS NULL
              AND (b.periodo_academico_id IS NULL OR b.periodo_academico_id = m.periodo_academico_id)
        WHERE m.eliminado_en IS NULL AND m.activo = true {filtro_periodo}
        GROUP BY c.id, c.nombre
        ORDER BY total_estudiantes DESC, c.nombre ASC
    """
    rows = db.execute(text(q), params).mappings().all()
    carreras = [
        {
            "carrera_id": int(r["carrera_id"]),
            "carrera_nombre": r["carrera_nombre"],
            "total_estudiantes": int(r["total_estudiantes"]),
            "regulares": int(r["regulares"]),
            "becados": int(r["becados"]),
            "congelados": int(r["congelados"]),
            "activos": max(int(r["total_estudiantes"]) - int(r["abandonos"]), 0),
            "abandonos": int(r["abandonos"]),
        }
        for r in rows
    ]
    return {
        "periodo_id": periodo_id,
        "periodo_ids": periodo_ids,
        "carreras": carreras,
    }


@router.get("/dashboard-academico/estudiantes", summary="Listado paginado de estudiantes para el Dashboard")
def dashboard_academico_estudiantes(
    tipo: str = Query("inscritos", pattern="^(inscritos|abandonos|activos|congelados|retirados|inactivos|licencias)$"),
    modalidad_id: int | None = Query(default=None),
    periodo_id: int | None = Query(default=None),
    periodo_ids: list[int] | None = Query(default=None),
    carrera_id: int | None = Query(default=None),
    carrera_ids: list[int] | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=500),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*GERENCIAL_READ_ROLES)),
) -> dict[str, Any]:
    """Retorna los estudiantes para las pestañas (inscritos, abandonos, activos, congelados, retirados, inactivos, licencias) con filtros y paginación."""
    where_sql, params = _parse_dashboard_filters(
        modalidad_id, periodo_id, carrera_id, search, periodo_ids, carrera_ids
    )

    if tipo == "inscritos":
        extra_inscritos = """
            AND COALESCE(ee.codigo, '') NOT IN ('ABANDONO', 'CONGELADO', 'SUSPENDIDO', 'INACTIVO', 'LICENCIA')
            AND NOT EXISTS (
                SELECT 1 FROM sgetecba.abandonos_estudiantes ae
                WHERE ae.estudiante_id = m.estudiante_id
                  AND ae.eliminado_en IS NULL
                  AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
            )
        """
        count_sql = f"""
            SELECT COUNT(DISTINCT e.id)
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            WHERE {where_sql} {extra_inscritos}
        """
        data_sql = f"""
            SELECT
                e.id                AS estudiante_id,
                e.nombre_completo,
                e.codigo_estudiante,
                e.cedula_identidad,
                c.id                AS carrera_id,
                c.nombre            AS carrera_nombre,
                pa.id               AS periodo_id,
                pa.nombre           AS periodo_nombre,
                MAX(COALESCE(t.nombre, 'Sin asignar')) AS turno_nombre,
                MAX(m.numero_matricula) AS numero_matricula,
                MAX(m.fecha_matricula) AS fecha_matricula
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            WHERE {where_sql} {extra_inscritos}
            GROUP BY e.id, e.nombre_completo, e.codigo_estudiante, e.cedula_identidad, c.id, c.nombre, pa.id, pa.nombre
            ORDER BY e.nombre_completo ASC
            LIMIT :limit OFFSET :offset
        """
    elif tipo == "abandonos":
        extra_aband = """
            AND (
                ae.id IS NOT NULL
                OR COALESCE(ee.codigo, '') = 'ABANDONO'
                OR e.estado_estudiante_id = 4
            )
        """
        count_sql = f"""
            SELECT COUNT(DISTINCT e.id)
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.abandonos_estudiantes ae ON ae.estudiante_id = m.estudiante_id
                 AND ae.eliminado_en IS NULL
                 AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
            WHERE {where_sql} {extra_aband}
        """
        data_sql = f"""
            SELECT
                e.id                AS estudiante_id,
                e.nombre_completo,
                e.codigo_estudiante,
                e.cedula_identidad,
                c.id                AS carrera_id,
                c.nombre            AS carrera_nombre,
                pa.id               AS periodo_id,
                pa.nombre           AS periodo_nombre,
                MAX(COALESCE(t.nombre, 'Sin asignar')) AS turno_nombre,
                MAX(COALESCE(ma.nombre, 'Sin especificar')) AS motivo_abandono,
                MAX(COALESCE(ae.fecha_abandono, e.actualizado_en::date)) AS fecha_abandono,
                MAX(COALESCE(ae.tipo_abandono, 'INSTITUCIONAL')) AS tipo_abandono
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            LEFT JOIN sgetecba.abandonos_estudiantes ae ON ae.estudiante_id = m.estudiante_id
                 AND ae.eliminado_en IS NULL
                 AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
            LEFT JOIN sgetecba.motivos_abandono ma ON ma.id = ae.motivo_abandono_id
            WHERE {where_sql} {extra_aband}
            GROUP BY e.id, e.nombre_completo, e.codigo_estudiante, e.cedula_identidad, c.id, c.nombre, pa.id, pa.nombre
            ORDER BY MAX(COALESCE(ae.fecha_abandono, e.actualizado_en::date)) DESC, e.nombre_completo ASC
            LIMIT :limit OFFSET :offset
        """
    elif tipo in ("congelados", "retirados", "inactivos", "licencias"):
        # Mapeo según el estado específico
        cond_map = {
            "congelados": ("CONGELADO", 14),
            "retirados": ("SUSPENDIDO", 5),
            "inactivos": ("INACTIVO", 2),
            "licencias": ("LICENCIA", 7),
        }
        cod_target, id_target = cond_map[tipo]
        extra_estado = f"""
            AND (UPPER(ee.codigo) = '{cod_target}' OR ee.id = {id_target} OR UPPER(ee.nombre) LIKE '%{cod_target[:5]}%')
            AND NOT EXISTS (
                SELECT 1 FROM sgetecba.abandonos_estudiantes ae
                WHERE ae.estudiante_id = m.estudiante_id
                  AND ae.eliminado_en IS NULL
                  AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
            )
        """

        count_sql = f"""
            SELECT COUNT(DISTINCT e.id)
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            WHERE {where_sql} {extra_estado}
        """
        data_sql = f"""
            SELECT
                e.id                AS estudiante_id,
                e.nombre_completo,
                e.codigo_estudiante,
                e.cedula_identidad,
                c.id                AS carrera_id,
                c.nombre            AS carrera_nombre,
                pa.id               AS periodo_id,
                pa.nombre           AS periodo_nombre,
                MAX(COALESCE(t.nombre, 'Sin asignar')) AS turno_nombre,
                MAX(COALESCE(ee.nombre, '{tipo.capitalize()}')) AS estado_cierre,
                MAX(m.numero_matricula) AS numero_matricula,
                MAX(m.fecha_matricula) AS fecha_matricula
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            WHERE {where_sql} {extra_estado}
            GROUP BY e.id, e.nombre_completo, e.codigo_estudiante, e.cedula_identidad, c.id, c.nombre, pa.id, pa.nombre
            ORDER BY e.nombre_completo ASC
            LIMIT :limit OFFSET :offset
        """
    else:  # activos
        extra_activos = """
            AND COALESCE(ee.codigo, '') NOT IN ('ABANDONO', 'INACTIVO', 'SUSPENDIDO', 'CONGELADO', 'LICENCIA')
            AND NOT EXISTS (
                SELECT 1 FROM sgetecba.abandonos_estudiantes ae
                WHERE ae.estudiante_id = m.estudiante_id
                  AND ae.eliminado_en IS NULL
                  AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
            )
        """
        count_sql = f"""
            SELECT COUNT(DISTINCT e.id)
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            WHERE {where_sql} {extra_activos}
        """
        data_sql = f"""
            SELECT
                e.id                AS estudiante_id,
                e.nombre_completo,
                e.codigo_estudiante,
                e.cedula_identidad,
                c.id                AS carrera_id,
                c.nombre            AS carrera_nombre,
                pa.id               AS periodo_id,
                pa.nombre           AS periodo_nombre,
                MAX(COALESCE(t.nombre, 'Sin asignar')) AS turno_nombre,
                MAX(COALESCE(ee.nombre, 'Activo')) AS estado_cierre
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            WHERE {where_sql} {extra_activos}
            GROUP BY e.id, e.nombre_completo, e.codigo_estudiante, e.cedula_identidad, c.id, c.nombre, pa.id, pa.nombre
            ORDER BY e.nombre_completo ASC
            LIMIT :limit OFFSET :offset
        """

    total = db.execute(text(count_sql), params).scalar() or 0
    offset = (page - 1) * page_size
    query_params = {**params, "limit": page_size, "offset": offset}
    rows = db.execute(text(data_sql), query_params).mappings().all()

    items = []
    for r in rows:
        d = dict(r)
        if "fecha_matricula" in d and d["fecha_matricula"]:
            d["fecha_matricula"] = str(d["fecha_matricula"])
        if "fecha_abandono" in d and d["fecha_abandono"]:
            d["fecha_abandono"] = str(d["fecha_abandono"])
        items.append(d)

    total_pages = (total + page_size - 1) // page_size if total > 0 else 1

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.get("/dashboard-academico/exportar-pdf", summary="Exportar reporte del Dashboard Académico en PDF")
def dashboard_academico_exportar_pdf(
    tipo: str = Query("inscritos", pattern="^(inscritos|abandonos|activos|congelados|retirados|inactivos|licencias)$"),
    modalidad_id: int | None = Query(default=None),
    periodo_id: int | None = Query(default=None),
    periodo_ids: list[int] | None = Query(default=None),
    carrera_id: int | None = Query(default=None),
    carrera_ids: list[int] | None = Query(default=None),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*GERENCIAL_READ_ROLES)),
) -> Response:
    """Genera un archivo PDF oficial con el formato institucional TECBA."""
    from app.services.pdf_utils import NARANJA as _NARANJA, caja_resumen, encabezado_institucional
    from reportlab.lib import colors as rl_colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    where_sql, params = _parse_dashboard_filters(
        modalidad_id, periodo_id, carrera_id, search, periodo_ids, carrera_ids
    )

    # Nombres de filtros para el encabezado
    mod_nombre = "Todas"
    if modalidad_id and modalidad_id > 0:
        m_row = db.execute(text("SELECT nombre FROM sgetecba.modalidades_academicas WHERE id = :id"), {"id": modalidad_id}).scalar()
        if m_row:
            mod_nombre = m_row
    per_nombre = "Todos"
    if periodo_ids is not None:
        valid_periodo_ids = list(dict.fromkeys(pid for pid in periodo_ids if pid > 0))
        if valid_periodo_ids:
            placeholders = []
            periodo_params: dict[str, int] = {}
            for index, pid in enumerate(valid_periodo_ids):
                key = f"periodo_id_{index}"
                placeholders.append(f":{key}")
                periodo_params[key] = pid
            nombres = db.execute(
                text(f"SELECT nombre FROM sgetecba.periodos_academicos WHERE id IN ({', '.join(placeholders)}) ORDER BY fecha_inicio ASC NULLS LAST, id ASC"),
                periodo_params,
            ).scalars().all()
            per_nombre = ", ".join(nombres) if nombres else "Ninguno"
        else:
            per_nombre = "Ninguno"
    elif periodo_id and periodo_id > 0:
        p_row = db.execute(text("SELECT nombre FROM sgetecba.periodos_academicos WHERE id = :id"), {"id": periodo_id}).scalar()
        if p_row:
            per_nombre = p_row
    carr_nombre = "Todas"
    if carrera_ids is not None:
        valid_carrera_ids = list(dict.fromkeys(cid for cid in carrera_ids if cid > 0))
        if valid_carrera_ids:
            placeholders = []
            carrera_params: dict[str, int] = {}
            for index, cid in enumerate(valid_carrera_ids):
                key = f"carrera_id_{index}"
                placeholders.append(f":{key}")
                carrera_params[key] = cid
            nombres = db.execute(
                text(f"SELECT nombre FROM sgetecba.carreras WHERE id IN ({', '.join(placeholders)}) ORDER BY nombre ASC"),
                carrera_params,
            ).scalars().all()
            carr_nombre = ", ".join(nombres) if nombres else "Ninguna"
        else:
            carr_nombre = "Ninguna"
    elif carrera_id and carrera_id > 0:
        c_row = db.execute(text("SELECT nombre FROM sgetecba.carreras WHERE id = :id"), {"id": carrera_id}).scalar()
        if c_row:
            carr_nombre = c_row

    if tipo == "inscritos":
        titulo_doc = "Reporte de Estudiantes Inscritos"
        extra_inscritos = """
            AND COALESCE(ee.codigo, '') NOT IN ('ABANDONO', 'CONGELADO', 'SUSPENDIDO', 'INACTIVO', 'LICENCIA')
            AND NOT EXISTS (
                SELECT 1 FROM sgetecba.abandonos_estudiantes ae
                WHERE ae.estudiante_id = m.estudiante_id
                  AND ae.eliminado_en IS NULL
                  AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
            )
        """
        query_sql = f"""
            SELECT e.nombre_completo, e.codigo_estudiante, e.cedula_identidad,
                   c.nombre AS carrera, pa.nombre AS periodo, MAX(COALESCE(t.nombre, '—')) AS turno,
                   MAX(m.numero_matricula) AS numero_matricula, MAX(m.fecha_matricula) AS fecha_matricula
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            WHERE {where_sql} {extra_inscritos}
            GROUP BY e.id, e.nombre_completo, e.codigo_estudiante, e.cedula_identidad, c.nombre, pa.nombre
            ORDER BY e.nombre_completo ASC
            LIMIT 2000
        """
        table_headers = ["Estudiante", "Código", "C.I.", "Carrera", "Período", "Turno", "N° Matrícula", "Fecha"]
        col_widths = [5.5 * cm, 2.3 * cm, 2.1 * cm, 4.4 * cm, 3.5 * cm, 2.3 * cm, 3.0 * cm, 2.2 * cm]
    elif tipo == "abandonos":
        titulo_doc = "Reporte de Abandonos Institucionales"
        extra_aband = "AND ae.eliminado_en IS NULL AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')"
        query_sql = f"""
            SELECT e.nombre_completo, e.codigo_estudiante, c.nombre AS carrera,
                   pa.nombre AS periodo, MAX(COALESCE(t.nombre, '—')) AS turno,
                   MAX(COALESCE(ma.nombre, 'Sin especificar')) AS motivo,
                   MAX(ae.fecha_abandono) AS fecha_abandono, MAX(COALESCE(ae.tipo_abandono, 'INSTITUCIONAL')) AS tipo_abandono
            FROM sgetecba.abandonos_estudiantes ae
            JOIN sgetecba.matriculaciones m ON m.estudiante_id = ae.estudiante_id
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            LEFT JOIN sgetecba.motivos_abandono ma ON ma.id = ae.motivo_abandono_id
            WHERE {where_sql} {extra_aband}
            GROUP BY e.id, e.nombre_completo, e.codigo_estudiante, c.nombre, pa.nombre
            ORDER BY MAX(ae.fecha_abandono) DESC, e.nombre_completo ASC
            LIMIT 2000
        """
        table_headers = ["Estudiante", "Código", "Carrera", "Período", "Turno", "Motivo", "Fecha", "Tipo"]
        col_widths = [5.5 * cm, 2.3 * cm, 4.4 * cm, 3.5 * cm, 2.3 * cm, 3.8 * cm, 2.2 * cm, 2.3 * cm]
    elif tipo in ("congelados", "retirados", "inactivos", "licencias"):
        titulos_map = {
            "congelados": "Reporte de Estudiantes Congelados",
            "retirados": "Reporte de Estudiantes Retirados",
            "inactivos": "Reporte de Estudiantes Inactivos",
            "licencias": "Reporte de Estudiantes con Licencia",
        }
        titulo_doc = titulos_map[tipo]
        cond_map = {
            "congelados": ("CONGELADO", 14),
            "retirados": ("SUSPENDIDO", 5),
            "inactivos": ("INACTIVO", 2),
            "licencias": ("LICENCIA", 7),
        }
        cod_target, id_target = cond_map[tipo]
        extra_estado = f"""
            AND (UPPER(ee.codigo) = '{cod_target}' OR ee.id = {id_target} OR UPPER(ee.nombre) LIKE '%{cod_target[:5]}%')
            AND NOT EXISTS (
                SELECT 1 FROM sgetecba.abandonos_estudiantes ae
                WHERE ae.estudiante_id = m.estudiante_id
                  AND ae.eliminado_en IS NULL
                  AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
            )
        """
        query_sql = f"""
            SELECT e.nombre_completo, e.codigo_estudiante, e.cedula_identidad,
                   c.nombre AS carrera, pa.nombre AS periodo, MAX(COALESCE(t.nombre, '—')) AS turno,
                   MAX(COALESCE(ee.nombre, '{tipo.capitalize()}')) AS estado
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            WHERE {where_sql} {extra_estado}
            GROUP BY e.id, e.nombre_completo, e.codigo_estudiante, e.cedula_identidad, c.nombre, pa.nombre
            ORDER BY e.nombre_completo ASC
            LIMIT 2000
        """
        table_headers = ["Estudiante", "Código", "C.I.", "Carrera", "Período", "Turno", "Estado"]
        col_widths = [6.2 * cm, 2.5 * cm, 2.3 * cm, 5.0 * cm, 4.0 * cm, 2.5 * cm, 2.8 * cm]
    else:  # activos
        titulo_doc = "Reporte de Estudiantes Activos al Cierre"
        extra_activos = """
            AND COALESCE(ee.codigo, '') NOT IN ('ABANDONO', 'INACTIVO', 'SUSPENDIDO', 'CONGELADO', 'LICENCIA')
            AND NOT EXISTS (
                SELECT 1 FROM sgetecba.abandonos_estudiantes ae
                WHERE ae.estudiante_id = m.estudiante_id
                  AND ae.eliminado_en IS NULL
                  AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
            )
        """
        query_sql = f"""
            SELECT e.nombre_completo, e.codigo_estudiante, e.cedula_identidad,
                   c.nombre AS carrera, pa.nombre AS periodo, MAX(COALESCE(t.nombre, '—')) AS turno,
                   MAX(COALESCE(ee.nombre, 'Activo')) AS estado_cierre
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            WHERE {where_sql} {extra_activos}
            GROUP BY e.id, e.nombre_completo, e.codigo_estudiante, e.cedula_identidad, c.nombre, pa.nombre
            ORDER BY e.nombre_completo ASC
            LIMIT 2000
        """
        table_headers = ["Estudiante", "Código", "C.I.", "Carrera", "Período", "Turno", "Estado al Cierre"]
        col_widths = [6.2 * cm, 2.5 * cm, 2.3 * cm, 5.0 * cm, 4.0 * cm, 2.5 * cm, 2.8 * cm]

    rows = db.execute(text(query_sql), params).fetchall()

    pw = landscape(A4)[0] - 3 * cm
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4),
        leftMargin=1.5 * cm, rightMargin=1.5 * cm,
        topMargin=1.5 * cm, bottomMargin=1.5 * cm,
    )

    story = []
    story += encabezado_institucional(pw, titulo_doc)
    story += caja_resumen([
        ("Modalidad", mod_nombre),
        ("Período", per_nombre),
        ("Carrera", carr_nombre),
        ("Total Registros", str(len(rows))),
    ], pw)

    tabla_data = [table_headers]
    for r in rows:
        row_vals = []
        for val in r:
            row_vals.append(str(val) if val is not None else "—")
        tabla_data.append(row_vals)

    tabla = Table(tabla_data, colWidths=col_widths, repeatRows=1)
    tabla.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), _NARANJA),
        ("TEXTCOLOR", (0, 0), (-1, 0), rl_colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [rl_colors.white, rl_colors.HexColor("#fff7f0")]),
        ("GRID", (0, 0), (-1, -1), 0.3, rl_colors.HexColor("#e2e8f0")),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(tabla)
    story.append(Spacer(1, 0.4 * cm))

    styles = getSampleStyleSheet()
    style_footer = ParagraphStyle("footer", parent=styles["Normal"], fontSize=8, textColor=rl_colors.HexColor("#94a3b8"))
    story.append(Paragraph(
        f"Generado el {date.today().strftime('%d/%m/%Y')} — SGETECBA · Sistema de Gestión Estudiantil TECBA",
        style_footer,
    ))

    doc.build(story)
    buffer.seek(0)
    return Response(
        content=buffer.read(),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=dashboard_academico_{tipo}.pdf"},
    )


@router.get("/dashboard-academico/exportar-excel", summary="Exportar reporte del Dashboard Académico en Excel")
def dashboard_academico_exportar_excel(
    tipo: str = Query("inscritos", pattern="^(inscritos|abandonos|activos|congelados|retirados|inactivos|licencias)$"),
    modalidad_id: int | None = Query(default=None),
    periodo_id: int | None = Query(default=None),
    periodo_ids: list[int] | None = Query(default=None),
    carrera_id: int | None = Query(default=None),
    carrera_ids: list[int] | None = Query(default=None),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*GERENCIAL_READ_ROLES)),
) -> Response:
    """Genera un archivo Excel (.xlsx) oficial con openpyxl respetando los filtros."""
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    where_sql, params = _parse_dashboard_filters(
        modalidad_id, periodo_id, carrera_id, search, periodo_ids, carrera_ids
    )

    if tipo == "inscritos":
        sheet_title = "Inscritos"
        extra_inscritos = """
            AND COALESCE(ee.codigo, '') NOT IN ('ABANDONO', 'CONGELADO', 'SUSPENDIDO', 'INACTIVO', 'LICENCIA')
            AND NOT EXISTS (
                SELECT 1 FROM sgetecba.abandonos_estudiantes ae
                WHERE ae.estudiante_id = m.estudiante_id
                  AND ae.eliminado_en IS NULL
                  AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
            )
        """
        query_sql = f"""
            SELECT e.nombre_completo, e.codigo_estudiante, e.cedula_identidad,
                   c.nombre AS carrera, pa.nombre AS periodo, MAX(COALESCE(t.nombre, 'Sin asignar')) AS turno,
                   MAX(m.numero_matricula) AS numero_matricula, MAX(m.fecha_matricula) AS fecha_matricula
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            WHERE {where_sql} {extra_inscritos}
            GROUP BY e.id, e.nombre_completo, e.codigo_estudiante, e.cedula_identidad, c.nombre, pa.nombre
            ORDER BY e.nombre_completo ASC
            LIMIT 5000
        """
        headers = ["Nombre Completo", "Código Estudiante", "Cédula de Identidad", "Carrera", "Período", "Turno", "N° Matrícula", "Fecha Matrícula"]
    elif tipo == "abandonos":
        sheet_title = "Abandonos"
        extra_aband = "AND ae.eliminado_en IS NULL AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')"
        query_sql = f"""
            SELECT e.nombre_completo, e.codigo_estudiante, c.nombre AS carrera,
                   pa.nombre AS periodo, MAX(COALESCE(t.nombre, 'Sin asignar')) AS turno,
                   MAX(COALESCE(ma.nombre, 'Sin especificar')) AS motivo,
                   MAX(ae.fecha_abandono) AS fecha_abandono, MAX(COALESCE(ae.tipo_abandono, 'INSTITUCIONAL')) AS tipo_abandono
            FROM sgetecba.abandonos_estudiantes ae
            JOIN sgetecba.matriculaciones m ON m.estudiante_id = ae.estudiante_id
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            LEFT JOIN sgetecba.motivos_abandono ma ON ma.id = ae.motivo_abandono_id
            WHERE {where_sql} {extra_aband}
            GROUP BY e.id, e.nombre_completo, e.codigo_estudiante, c.nombre, pa.nombre
            ORDER BY MAX(ae.fecha_abandono) DESC, e.nombre_completo ASC
            LIMIT 5000
        """
        headers = ["Nombre Completo", "Código Estudiante", "Carrera", "Período", "Turno", "Motivo de Abandono", "Fecha de Abandono", "Tipo de Abandono"]
    elif tipo in ("congelados", "retirados", "inactivos", "licencias"):
        titulos_map = {
            "congelados": "Congelados",
            "retirados": "Retirados",
            "inactivos": "Inactivos",
            "licencias": "Licencias",
        }
        sheet_title = titulos_map[tipo]
        cond_map = {
            "congelados": ("CONGELADO", 14),
            "retirados": ("SUSPENDIDO", 5),
            "inactivos": ("INACTIVO", 2),
            "licencias": ("LICENCIA", 7),
        }
        cod_target, id_target = cond_map[tipo]
        extra_estado = f"""
            AND (UPPER(ee.codigo) = '{cod_target}' OR ee.id = {id_target} OR UPPER(ee.nombre) LIKE '%{cod_target[:5]}%')
            AND NOT EXISTS (
                SELECT 1 FROM sgetecba.abandonos_estudiantes ae
                WHERE ae.estudiante_id = m.estudiante_id
                  AND ae.eliminado_en IS NULL
                  AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
            )
        """
        query_sql = f"""
            SELECT e.nombre_completo, e.codigo_estudiante, e.cedula_identidad,
                   c.nombre AS carrera, pa.nombre AS periodo, MAX(COALESCE(t.nombre, 'Sin asignar')) AS turno,
                   MAX(COALESCE(ee.nombre, '{tipo.capitalize()}')) AS estado
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            WHERE {where_sql} {extra_estado}
            GROUP BY e.id, e.nombre_completo, e.codigo_estudiante, e.cedula_identidad, c.nombre, pa.nombre
            ORDER BY e.nombre_completo ASC
            LIMIT 5000
        """
        headers = ["Nombre Completo", "Código Estudiante", "Cédula de Identidad", "Carrera", "Período", "Turno", "Estado"]
    else:  # activos
        sheet_title = "Activos al Cierre"
        extra_activos = """
            AND COALESCE(ee.codigo, '') NOT IN ('ABANDONO', 'INACTIVO', 'SUSPENDIDO', 'CONGELADO', 'LICENCIA')
            AND NOT EXISTS (
                SELECT 1 FROM sgetecba.abandonos_estudiantes ae
                WHERE ae.estudiante_id = m.estudiante_id
                  AND ae.eliminado_en IS NULL
                  AND (ae.inscripcion_id IS NULL OR UPPER(COALESCE(ae.tipo_abandono, '')) != 'MATERIA')
            )
        """
        query_sql = f"""
            SELECT e.nombre_completo, e.codigo_estudiante, e.cedula_identidad,
                   c.nombre AS carrera, pa.nombre AS periodo, MAX(COALESCE(t.nombre, 'Sin asignar')) AS turno,
                   MAX(COALESCE(ee.nombre, 'Activo')) AS estado_cierre
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            WHERE {where_sql} {extra_activos}
            GROUP BY e.id, e.nombre_completo, e.codigo_estudiante, e.cedula_identidad, c.nombre, pa.nombre
            ORDER BY e.nombre_completo ASC
            LIMIT 5000
        """
        headers = ["Nombre Completo", "Código Estudiante", "Cédula de Identidad", "Carrera", "Período", "Turno", "Estado al Cierre"]

    rows = db.execute(text(query_sql), params).fetchall()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_title

    # Estilos
    title_font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    title_fill = PatternFill(start_color="1E3A5F", end_color="1E3A5F", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="DC661F", end_color="DC661F", fill_type="solid")
    border_thin = Border(
        left=Side(style="thin", color="E2E8F0"),
        right=Side(style="thin", color="E2E8F0"),
        top=Side(style="thin", color="E2E8F0"),
        bottom=Side(style="thin", color="E2E8F0"),
    )
    alt_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

    # Fila 1: Título institucional
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    title_cell = ws.cell(row=1, column=1, value=f"SGETECBA — Dashboard Académico ({sheet_title})")
    title_cell.font = title_font
    title_cell.fill = title_fill
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 32

    # Fila 2: Subtítulo
    ws.cell(row=2, column=1, value=f"Generado el {date.today().strftime('%d/%m/%Y')} | Total registros: {len(rows)}").font = Font(size=9, italic=True, color="64748B")
    ws.row_dimensions[2].height = 18

    # Fila 4: Encabezados de tabla
    for col_idx, h in enumerate(headers, start=1):
        c = ws.cell(row=4, column=col_idx, value=h)
        c.font = header_font
        c.fill = header_fill
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border_thin
    ws.row_dimensions[4].height = 24

    # Filas de datos
    for row_idx, r in enumerate(rows, start=5):
        is_even = (row_idx % 2 == 0)
        for col_idx, val in enumerate(r, start=1):
            cell_val = str(val) if val is not None else ""
            c = ws.cell(row=row_idx, column=col_idx, value=cell_val)
            c.border = border_thin
            if is_even:
                c.fill = alt_fill
            c.alignment = Alignment(vertical="center")
        ws.row_dimensions[row_idx].height = 20

    # Autoajuste de anchos de columna
    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    return Response(
        content=buffer.read(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=dashboard_academico_{tipo}.xlsx"},
    )

