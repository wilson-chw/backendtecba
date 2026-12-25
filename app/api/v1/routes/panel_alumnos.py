"""Panel de Alumnos — expediente integral del estudiante.

Expone búsqueda de estudiantes, expediente consolidado (datos personales,
historial académico/notas, planes de pago, pagos y deudas) y exportaciones
en Excel para uso de Administración y Asistente Académico.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from io import BytesIO
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO
from app.crud.estudiantes_crud import _resolve_fotos
from app.services.rendimiento_academico_service import calcular_aprobado

router = APIRouter()

PANEL_ALUMNOS_ROLES = (ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO)

_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

_XLSX_READY = False


def _ensure_xlsx() -> None:
    """Carga openpyxl solo al exportar Excel para reducir memoria por proceso."""
    global _XLSX_READY, Workbook, Alignment, Border, Font, PatternFill, Side, get_column_letter
    global _HEADER_FILL, _HEADER_FONT, _BODY_FONT, _BOLD_FONT, _TITLE_FONT, _SUBTITLE_FONT, _THIN, _BORDER
    if _XLSX_READY:
        return
    from openpyxl import Workbook as _Workbook
    from openpyxl.styles import (
        Alignment as _Alignment,
        Border as _Border,
        Font as _Font,
        PatternFill as _PatternFill,
        Side as _Side,
    )
    from openpyxl.utils import get_column_letter as _get_column_letter

    Workbook = _Workbook
    Alignment = _Alignment
    Border = _Border
    Font = _Font
    PatternFill = _PatternFill
    Side = _Side
    get_column_letter = _get_column_letter
    _HEADER_FILL = PatternFill("solid", fgColor="DC661F")
    _HEADER_FONT = Font(bold=True, color="FFFFFF", size=10)
    _BODY_FONT = Font(size=10)
    _BOLD_FONT = Font(bold=True, size=10)
    _TITLE_FONT = Font(bold=True, size=14, color="0F172A")
    _SUBTITLE_FONT = Font(bold=True, size=11, color="334155")
    _THIN = Side(style="thin", color="E2E8F0")
    _BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
    _XLSX_READY = True


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _num(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return default


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _to_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _year_from_value(value: Any) -> int | None:
    d = _to_date(value)
    return d.year if d else None


def _gestion_sort_key(label: str | None) -> tuple[int, int]:
    value = (label or "").upper()
    years = re.findall(r"(20\d{2})", value)
    year = int(years[-1]) if years else 0
    if not year:
        match = re.search(r"(?<!\d)(\d{2})(?!\d)", value)
        if match:
            short = int(match.group(1))
            if 10 <= short <= 40:
                year = 2000 + short
    semester = 0
    if re.search(r"\bIII\b", value):
        semester = 3
    elif re.search(r"\bII\b", value) or value.startswith("II-"):
        semester = 2
    elif re.search(r"\bI\b", value) or value.startswith("I-"):
        semester = 1
    return (year, semester)


def _resumen_materias(materias: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(materias)
    con_nota = [m for m in materias if m.get("nota_final") is not None]
    aprobadas = sum(1 for m in materias if m.get("aprobado") is True)
    reprobadas = sum(1 for m in materias if m.get("aprobado") is False)
    promedio = (
        round(sum(float(m["nota_final"]) for m in con_nota) / len(con_nota), 1)
        if con_nota
        else None
    )
    if total == 0:
        estado = "SIN_MATERIAS"
    elif reprobadas > 0:
        estado = "CON_REPROBADAS"
    elif len(con_nota) < total:
        estado = "CON_PENDIENTES"
    else:
        estado = "APROBO_TODAS"
    return {
        "total_materias": total,
        "con_nota": len(con_nota),
        "aprobadas": aprobadas,
        "reprobadas": reprobadas,
        "sin_nota": total - len(con_nota),
        "promedio": promedio,
        "estado_gestion": estado,
    }


def _calificacion_order(tipo: str | None) -> tuple[int, str]:
    order = {
        "PARCIAL1": 1,
        "P1": 1,
        "PARCIAL2": 2,
        "P2": 2,
        "PARCIAL3": 3,
        "P3": 3,
        "EF": 4,
        "EXAMEN_FINAL": 4,
        "FINAL": 5,
        "RECUPERATORIO": 6,
        "HABILITACION": 7,
    }
    normalized = (tipo or "").upper().strip()
    return (order.get(normalized, 50), normalized)


# ─────────────────────────────────────────────────────────────────────────────
# Búsqueda
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/buscar")
def buscar_estudiantes_panel(
    q: str = Query(default="", max_length=120),
    limit: int = Query(default=25, ge=1, le=50),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*PANEL_ALUMNOS_ROLES)),
) -> list[dict[str, Any]]:
    """Busca estudiantes por nombre, CI, código o correo."""
    term = (q or "").strip()
    if len(term) < 2:
        return []

    rows = db.execute(
        text("""
            SELECT
                e.id,
                COALESCE(e.nombre_completo, '') AS nombre_completo,
                e.cedula_identidad,
                e.codigo_estudiante,
                e.activo,
                COALESCE(ee.nombre, '') AS estado_estudiante,
                COALESCE(ee.codigo, '') AS estado_codigo,
                COALESCE(c.nombre, cm.nombre, cp.nombre, '') AS carrera_nombre
            FROM sgetecba.estudiantes e
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            LEFT JOIN sgetecba.carreras c ON c.id = e.carrera_id
            LEFT JOIN sgetecba.carreras cp ON cp.id = e.carrera_preinscripcion_id
            LEFT JOIN LATERAL (
                SELECT m.carrera_id
                FROM sgetecba.matriculaciones m
                WHERE m.estudiante_id = e.id
                  AND m.eliminado_en IS NULL
                  AND m.activo = TRUE
                ORDER BY m.id DESC
                LIMIT 1
            ) lm ON TRUE
            LEFT JOIN sgetecba.carreras cm ON cm.id = lm.carrera_id
            WHERE e.eliminado_en IS NULL
              AND (
                  COALESCE(e.nombre_completo, '') ILIKE :term
                  OR COALESCE(e.nombres, '') ILIKE :term
                  OR COALESCE(e.apellido_paterno, '') ILIKE :term
                  OR COALESCE(e.apellido_materno, '') ILIKE :term
                  OR COALESCE(e.cedula_identidad, '') ILIKE :term
                  OR COALESCE(e.codigo_estudiante, '') ILIKE :term
                  OR COALESCE(e.correo::text, '') ILIKE :term
              )
            ORDER BY e.nombre_completo ASC, e.id ASC
            LIMIT :limit
        """),
        {"term": f"%{term}%", "limit": limit},
    ).mappings().all()

    return [
        {
            "id": int(r["id"]),
            "nombre_completo": r["nombre_completo"],
            "cedula_identidad": r["cedula_identidad"],
            "codigo_estudiante": r["codigo_estudiante"],
            "carrera_nombre": r["carrera_nombre"],
            "estado_estudiante": r["estado_estudiante"],
            "estado_codigo": r["estado_codigo"],
            "activo": bool(r["activo"]),
        }
        for r in rows
    ]


# ─────────────────────────────────────────────────────────────────────────────
# Expediente
# ─────────────────────────────────────────────────────────────────────────────

def _cargar_estudiante(db: Session, estudiante_id: int) -> dict[str, Any]:
    row = db.execute(
        text("""
            SELECT
                e.id,
                e.codigo_estudiante,
                e.cedula_identidad,
                e.emision_ci,
                e.extension_ci,
                e.nombres,
                e.apellido_paterno,
                e.apellido_materno,
                COALESCE(e.nombre_completo, '') AS nombre_completo,
                e.fecha_nacimiento,
                g.nombre AS genero_nombre,
                e.phone AS telefono,
                e.correo::text AS correo,
                e.correo_institucional,
                e.direccion,
                e.activo,
                e.observacion,
                e.carrera_id,
                COALESCE(c.nombre, cm.nombre, cp.nombre, '') AS carrera_nombre,
                f.nombre AS facultad_nombre,
                e.turno_id,
                t.nombre AS turno_nombre,
                e.fecha_inscripcion,
                e.gestion_ingreso,
                e.tipo_inscripcion,
                e.anio_pensum,
                e.trabaja,
                e.lugar_trabajo,
                e.horario_trabajo,
                e.estado_estudiante_id,
                COALESCE(ee.nombre, '') AS estado_estudiante,
                COALESCE(ee.codigo, '') AS estado_codigo,
                e.carrera_preinscripcion_id,
                cp.nombre AS carrera_preinscripcion_nombre,
                e.registrado_por_id,
                u.nombre_completo AS registrado_por_nombre
            FROM sgetecba.estudiantes e
            LEFT JOIN sgetecba.generos g ON g.id = e.genero_id
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            LEFT JOIN sgetecba.carreras c ON c.id = e.carrera_id
            LEFT JOIN sgetecba.carreras cp ON cp.id = e.carrera_preinscripcion_id
            LEFT JOIN LATERAL (
                SELECT m.carrera_id
                FROM sgetecba.matriculaciones m
                WHERE m.estudiante_id = e.id
                  AND m.eliminado_en IS NULL
                  AND m.activo = TRUE
                ORDER BY m.id DESC
                LIMIT 1
            ) lm ON TRUE
            LEFT JOIN sgetecba.carreras cm ON cm.id = lm.carrera_id
            LEFT JOIN sgetecba.facultades f ON f.id = COALESCE(c.facultad_id, cm.facultad_id, cp.facultad_id)
            LEFT JOIN sgetecba.turnos t ON t.id = e.turno_id
            LEFT JOIN sgetecba.usuarios u ON u.id = e.registrado_por_id
            WHERE e.id = :eid AND e.eliminado_en IS NULL
            LIMIT 1
        """),
        {"eid": estudiante_id},
    ).mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Estudiante no encontrado.",
        )
    data = dict(row)
    foto_perfil, _, _ = _resolve_fotos(estudiante_id)
    data["foto_perfil_url"] = foto_perfil
    data["fecha_nacimiento"] = _iso(data.get("fecha_nacimiento"))
    data["fecha_inscripcion"] = _iso(data.get("fecha_inscripcion"))
    data["gestion_ingreso"] = _iso(data.get("gestion_ingreso"))
    return data


def _cargar_historial_sistema(db: Session, estudiante_id: int) -> list[dict[str, Any]]:
    has_desglose = bool(
        db.execute(text("SELECT to_regclass('sgetecba.desglose_notas') IS NOT NULL")).scalar()
    )
    if has_desglose:
        join_desglose = """
            LEFT JOIN sgetecba.desglose_notas dn
                ON dn.oferta_asignatura_id = oa.id
               AND dn.estudiante_id = i.estudiante_id
        """
        nota_desglose_sql = "dn.nota_final"
    else:
        join_desglose = ""
        nota_desglose_sql = "NULL::double precision"

    rows = db.execute(
        text(f"""
            SELECT
                i.id AS inscripcion_id,
                i.estado_inscripcion_id,
                ei.nombre AS estado_inscripcion,
                oa.id AS oferta_asignatura_id,
                oa.periodo_academico_id AS periodo_id,
                pa.codigo AS periodo_codigo,
                pa.nombre AS periodo_nombre,
                pa.fecha_inicio,
                pa.fecha_fin,
                pa.actual AS periodo_actual,
                pa.activo AS periodo_activo,
                pa.anio_pensum AS periodo_anio,
                oa.carrera_id,
                COALESCE(c.nombre, 'Sin Carrera') AS carrera_nombre,
                a.id AS asignatura_id,
                COALESCE(a.codigo, '') AS asignatura_codigo,
                COALESCE(a.nombre, 'Sin Asignatura') AS asignatura_nombre,
                COALESCE(na.nombre, '') AS nivel_nombre,
                COALESCE(t.nombre, '') AS turno_nombre,
                COALESCE(gr.codigo, '') AS grupo_codigo,
                {nota_desglose_sql} AS nota_desglose,
                cal.valor AS nota_calificacion,
                cal.tipo_nota AS tipo_calificacion
            FROM sgetecba.inscripciones i
            JOIN sgetecba.ofertas_asignaturas oa
                ON oa.id = i.oferta_asignatura_id AND oa.eliminado_en IS NULL
            JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
            LEFT JOIN sgetecba.periodos_academicos pa
                ON pa.id = oa.periodo_academico_id AND pa.eliminado_en IS NULL
            LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
            LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
            LEFT JOIN sgetecba.grupos gr ON gr.id = oa.grupo_id
            LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
            {join_desglose}
            LEFT JOIN LATERAL (
                SELECT c2.valor, c2.tipo_nota
                FROM sgetecba.calificaciones c2
                WHERE c2.inscripcion_id = i.id
                  AND c2.eliminado_en IS NULL
                  AND c2.activo = true
                  AND UPPER(c2.tipo_nota) IN ('FINAL', 'RECUPERATORIO', 'HABILITACION')
                ORDER BY
                    CASE WHEN c2.aprobado IS TRUE THEN 0 ELSE 1 END,
                    CASE UPPER(c2.tipo_nota)
                        WHEN 'HABILITACION' THEN 0
                        WHEN 'RECUPERATORIO' THEN 1
                        ELSE 2
                    END,
                    c2.id DESC
                LIMIT 1
            ) cal ON TRUE
            WHERE i.estudiante_id = :eid
              AND i.eliminado_en IS NULL
            ORDER BY pa.fecha_inicio DESC NULLS LAST, oa.periodo_academico_id DESC,
                     c.nombre, na.id NULLS LAST, a.nombre
        """),
        {"eid": estudiante_id},
    ).mappings().all()

    cal_rows = db.execute(
        text("""
            SELECT
                c.inscripcion_id,
                c.id,
                c.tipo_nota,
                c.valor,
                c.aprobado,
                c.fecha_registro,
                c.observacion,
                COALESCE(u.nombre_completo, '') AS registrado_por_nombre
            FROM sgetecba.calificaciones c
            JOIN sgetecba.inscripciones i ON i.id = c.inscripcion_id
            LEFT JOIN sgetecba.usuarios u ON u.id = c.registrado_por
            WHERE i.estudiante_id = :eid
              AND i.eliminado_en IS NULL
              AND c.eliminado_en IS NULL
              AND c.activo = true
            ORDER BY c.id
        """),
        {"eid": estudiante_id},
    ).mappings().all()

    calificaciones_por_inscripcion: dict[int, list[dict[str, Any]]] = {}
    for c in cal_rows:
        calificaciones_por_inscripcion.setdefault(int(c["inscripcion_id"]), []).append(
            {
                "id": int(c["id"]),
                "tipo_nota": c["tipo_nota"],
                "valor": _num(c["valor"]),
                "aprobado": c["aprobado"],
                "fecha_registro": _iso(c["fecha_registro"]),
                "observacion": c["observacion"],
                "registrado_por_nombre": c["registrado_por_nombre"],
            }
        )
    for lista in calificaciones_por_inscripcion.values():
        lista.sort(key=lambda item: _calificacion_order(item.get("tipo_nota")))

    periodos_map: dict[int, dict[str, Any]] = {}
    for r in rows:
        carrera_nombre = r["carrera_nombre"] or "Sin Carrera"
        asignatura_nombre = r["asignatura_nombre"] or "Sin Asignatura"
        nota_raw = (
            r["nota_calificacion"]
            if r["nota_calificacion"] is not None
            else r["nota_desglose"]
        )
        nota = round(float(nota_raw), 2) if nota_raw is not None else None
        if nota is not None:
            aprobado = calcular_aprobado(nota, carrera_nombre, asignatura_nombre)
            estado = "APROBADO" if aprobado else "REPROBADO"
            tipo_nota = (
                r["tipo_calificacion"]
                if r["nota_calificacion"] is not None
                else "DESGLOSE"
            )
        else:
            aprobado = None
            estado = "SIN NOTA"
            tipo_nota = None

        materias_califs = calificaciones_por_inscripcion.get(int(r["inscripcion_id"]), [])
        materia = {
            "key": f"insc:{int(r['inscripcion_id'])}",
            "origen": "SISTEMA",
            "inscripcion_id": int(r["inscripcion_id"]),
            "oferta_asignatura_id": int(r["oferta_asignatura_id"]),
            "asignatura_id": int(r["asignatura_id"]),
            "asignatura_codigo": (r["asignatura_codigo"] or "").strip(),
            "asignatura_nombre": asignatura_nombre,
            "carrera_nombre": carrera_nombre,
            "nivel_nombre": (r["nivel_nombre"] or "").strip(),
            "turno_nombre": (r["turno_nombre"] or "").strip(),
            "grupo_codigo": (r["grupo_codigo"] or "").strip(),
            "estado_inscripcion": r["estado_inscripcion"] or "",
            "nota_final": nota,
            "tipo_nota": tipo_nota,
            "aprobado": aprobado,
            "estado": estado,
            "calificaciones": materias_califs,
        }

        pid = int(r["periodo_id"]) if r["periodo_id"] is not None else 0
        if pid not in periodos_map:
            periodo_anio = r["periodo_anio"]
            fecha_inicio = _to_date(r["fecha_inicio"])
            gestion = str(periodo_anio or (fecha_inicio.year if fecha_inicio else "") or "")
            periodos_map[pid] = {
                "key": f"periodo:{pid}",
                "origen": "SISTEMA",
                "periodo_id": pid or None,
                "gestion": gestion,
                "periodo_codigo": (r["periodo_codigo"] or "").strip(),
                "periodo_nombre": r["periodo_nombre"] or "Sin Período",
                "label": r["periodo_nombre"] or "Sin Período",
                "periodo_actual": bool(r["periodo_actual"]),
                "periodo_activo": bool(r["periodo_activo"]),
                "fecha_inicio": _iso(r["fecha_inicio"]),
                "fecha_fin": _iso(r["fecha_fin"]),
                "materias": [],
                "_sort_fecha": str(r["fecha_inicio"] or ""),
            }
        periodos_map[pid]["materias"].append(materia)

    gestiones: list[dict[str, Any]] = []
    for gestion in periodos_map.values():
        gestion.pop("_sort_fecha", None)
        gestion["materias"].sort(
            key=lambda m: (m["asignatura_codigo"] or "ZZZZ", m["asignatura_nombre"])
        )
        gestion["resumen"] = _resumen_materias(gestion["materias"])
        gestiones.append(gestion)

    return gestiones


def _cargar_historial_historico(
    db: Session, estudiante_id: int, cedula_identidad: str | None
) -> list[dict[str, Any]]:
    ci = (cedula_identidad or "").strip()
    rows = db.execute(
        text("""
            SELECT
                nf.id,
                nf.asignatura_id,
                COALESCE(a.nombre, nf.cod_subject, 'Sin Asignatura') AS asignatura_nombre,
                COALESCE(a.codigo, nf.cod_subject, '') AS asignatura_codigo,
                COALESCE(c.nombre, nf.cod_career, 'Sin Carrera') AS carrera_nombre,
                COALESCE(nf.gestion, 'Histórico') AS gestion,
                COALESCE(nf.periodo, 'Único') AS periodo_nombre,
                nf.nota_final,
                nf.instancia,
                nf.estado,
                nf.observacion
            FROM sgetecba.notas_finales nf
            LEFT JOIN sgetecba.asignaturas a ON a.id = nf.asignatura_id
            LEFT JOIN sgetecba.carreras c ON c.id = nf.carrera_id
            WHERE nf.eliminado_en IS NULL
              AND (
                  nf.estudiante_id = :eid
                  OR (
                      nf.estudiante_id IS NULL
                      AND :ci <> ''
                      AND TRIM(COALESCE(nf.ci_student, '')) = :ci
                  )
              )
            ORDER BY nf.gestion DESC NULLS LAST, nf.id DESC
        """),
        {"eid": estudiante_id, "ci": ci},
    ).mappings().all()

    grupos: dict[str, dict[str, Any]] = {}
    for nf in rows:
        gestion_label = str(nf["gestion"] or "Histórico").strip() or "Histórico"
        if gestion_label not in grupos:
            grupos[gestion_label] = {
                "key": f"historico:{gestion_label}",
                "origen": "HISTORICO",
                "periodo_id": None,
                "gestion": gestion_label,
                "periodo_codigo": gestion_label,
                "periodo_nombre": gestion_label,
                "label": gestion_label,
                "periodo_actual": False,
                "periodo_activo": False,
                "fecha_inicio": None,
                "fecha_fin": None,
                "materias": [],
            }
        nota = _num(nf["nota_final"]) if nf["nota_final"] is not None else None
        estado_nf = str(nf["estado"] or "").strip().upper()
        if estado_nf == "APROBADO":
            aprobado: bool | None = True
        elif estado_nf in {"REPROBADO", "ABANDONO"}:
            aprobado = False
        elif nota is not None:
            aprobado = calcular_aprobado(
                nota,
                nf["carrera_nombre"] or "Sin Carrera",
                nf["asignatura_nombre"] or "Sin Asignatura",
            )
        else:
            aprobado = None
        if estado_nf == "ABANDONO":
            estado = "ABANDONO"
        elif aprobado is True:
            estado = "APROBADO"
        elif aprobado is False:
            estado = "REPROBADO"
        else:
            estado = "SIN NOTA"
        grupos[gestion_label]["materias"].append(
            {
                "key": f"nf:{int(nf['id'])}",
                "origen": "HISTORICO",
                "inscripcion_id": None,
                "oferta_asignatura_id": None,
                "asignatura_id": nf["asignatura_id"],
                "asignatura_codigo": (nf["asignatura_codigo"] or "").strip(),
                "asignatura_nombre": nf["asignatura_nombre"] or "Sin Asignatura",
                "carrera_nombre": nf["carrera_nombre"] or "Sin Carrera",
                "nivel_nombre": "Histórico",
                "turno_nombre": "",
                "grupo_codigo": "",
                "estado_inscripcion": "Histórico",
                "nota_final": nota,
                "tipo_nota": "HISTORICO",
                "aprobado": aprobado,
                "estado": estado,
                "instancia": _num(nf["instancia"]) if nf["instancia"] is not None else None,
                "calificaciones": [],
            }
        )

    resultado: list[dict[str, Any]] = []
    for gestion_label, grupo in grupos.items():
        grupo["materias"].sort(
            key=lambda m: (m["asignatura_codigo"] or "ZZZZ", m["asignatura_nombre"])
        )
        grupo["resumen"] = _resumen_materias(grupo["materias"])
        grupo["_sort_key"] = _gestion_sort_key(gestion_label)
        resultado.append(grupo)

    resultado.sort(key=lambda g: g.pop("_sort_key"), reverse=True)
    return resultado


def _cargar_matriculaciones(db: Session, estudiante_id: int) -> list[dict[str, Any]]:
    rows = db.execute(
        text("""
            SELECT
                m.id,
                m.numero_matricula,
                m.periodo_academico_id AS periodo_id,
                pa.nombre AS periodo_nombre,
                pa.codigo AS periodo_codigo,
                pa.actual AS periodo_actual,
                m.carrera_id,
                COALESCE(c.nombre, 'Sin Carrera') AS carrera_nombre,
                m.tipo_inscripcion,
                m.fecha_matricula,
                m.observacion,
                m.activo
            FROM sgetecba.matriculaciones m
            LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.carreras c ON c.id = m.carrera_id
            WHERE m.estudiante_id = :eid
              AND m.eliminado_en IS NULL
            ORDER BY pa.fecha_inicio DESC NULLS LAST, m.id DESC
        """),
        {"eid": estudiante_id},
    ).mappings().all()
    return [
        {
            "id": int(r["id"]),
            "numero_matricula": r["numero_matricula"],
            "periodo_id": int(r["periodo_id"]) if r["periodo_id"] is not None else None,
            "periodo_nombre": r["periodo_nombre"] or "Sin Período",
            "periodo_codigo": r["periodo_codigo"] or "",
            "periodo_actual": bool(r["periodo_actual"]),
            "carrera_id": int(r["carrera_id"]) if r["carrera_id"] is not None else None,
            "carrera_nombre": r["carrera_nombre"],
            "tipo_inscripcion": r["tipo_inscripcion"] or "",
            "fecha_matricula": _iso(r["fecha_matricula"]),
            "observacion": r["observacion"],
            "activo": bool(r["activo"]),
        }
        for r in rows
    ]


def _cargar_beca(db: Session, estudiante_id: int) -> dict[str, Any] | None:
    row = db.execute(
        text("""
            SELECT
                be.id,
                be.tipo_beca_id,
                tb.nombre AS tipo_beca_nombre,
                tb.codigo AS tipo_beca_codigo,
                COALESCE(be.porcentaje_real, tb.porcentaje_descuento, 0) AS porcentaje_real,
                be.condicion,
                be.observacion,
                COALESCE(be.documento_pendiente, false) AS documento_pendiente,
                pa.nombre AS periodo_nombre
            FROM sgetecba.becas_estudiante be
            JOIN sgetecba.tipos_beca tb ON tb.id = be.tipo_beca_id
            LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = be.periodo_academico_id
            WHERE be.estudiante_id = :eid
              AND be.activo = true
              AND be.eliminado_en IS NULL
            ORDER BY be.creado_en DESC NULLS LAST, be.id DESC
            LIMIT 1
        """),
        {"eid": estudiante_id},
    ).mappings().first()
    if not row:
        return None
    return {
        "id": int(row["id"]),
        "tipo_beca_id": int(row["tipo_beca_id"]),
        "tipo_beca_nombre": row["tipo_beca_nombre"],
        "tipo_beca_codigo": row["tipo_beca_codigo"],
        "porcentaje_real": _num(row["porcentaje_real"]),
        "condicion": row["condicion"] or "BECADO",
        "observacion": row["observacion"],
        "documento_pendiente": bool(row["documento_pendiente"]),
        "periodo_nombre": row["periodo_nombre"],
    }


def _cargar_pagos(db: Session, estudiante_id: int) -> list[dict[str, Any]]:
    rows = db.execute(
        text("""
            SELECT
                pe.id,
                pe.numero_recibo,
                pe.fecha_pago,
                pe.concepto,
                pe.descripcion,
                pe.monto,
                pe.metodo_pago,
                pe.estado,
                pe.observacion,
                pe.grupo_comprobante,
                pe.plan_item_id,
                ppi.nro_cuota,
                ppi.tipo AS item_tipo,
                ppi.plan_id,
                ppe.periodo_academico_id AS periodo_id,
                pa.nombre AS periodo_nombre
            FROM sgetecba.pagos_estudiante pe
            LEFT JOIN sgetecba.plan_pago_items ppi ON ppi.id = pe.plan_item_id
            LEFT JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = ppi.plan_id
            LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = ppe.periodo_academico_id
            WHERE pe.estudiante_id = :eid
              AND pe.eliminado_en IS NULL
            ORDER BY pe.fecha_pago DESC, pe.id DESC
        """),
        {"eid": estudiante_id},
    ).mappings().all()
    return [
        {
            "id": int(r["id"]),
            "numero_recibo": r["numero_recibo"] or f"REC-{int(r['id'])}",
            "fecha_pago": _iso(r["fecha_pago"]),
            "concepto": r["concepto"] or "",
            "descripcion": r["descripcion"] or r["concepto"] or "",
            "monto": _num(r["monto"]),
            "metodo_pago": r["metodo_pago"] or "",
            "estado": r["estado"] or "REGISTRADO",
            "observacion": r["observacion"],
            "grupo_comprobante": r["grupo_comprobante"],
            "plan_item_id": int(r["plan_item_id"]) if r["plan_item_id"] is not None else None,
            "plan_id": int(r["plan_id"]) if r["plan_id"] is not None else None,
            "nro_cuota": r["nro_cuota"],
            "item_tipo": r["item_tipo"],
            "periodo_id": int(r["periodo_id"]) if r["periodo_id"] is not None else None,
            "periodo_nombre": r["periodo_nombre"],
        }
        for r in rows
    ]


def _cargar_planes_y_deudas(
    db: Session, estudiante_id: int, pagos: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], float, int, float]:
    plan_rows = db.execute(
        text("""
            SELECT
                p.id,
                p.estudiante_id,
                p.matriculacion_id,
                p.periodo_academico_id AS periodo_id,
                p.carrera_id,
                COALESCE(c.nombre, 'Sin Carrera') AS carrera_nombre,
                pa.nombre AS periodo_nombre,
                pa.codigo AS periodo_codigo,
                pa.actual AS periodo_actual,
                pa.anio_pensum AS periodo_anio,
                pa.fecha_inicio AS periodo_fecha_inicio,
                p.total_plan,
                p.total_inicial,
                p.total_colegiatura,
                p.anticipo_aplicado,
                p.total_pagado,
                p.total_beca,
                p.total_descuento,
                p.saldo,
                p.estado,
                p.observacion,
                p.fecha_generacion
            FROM sgetecba.planes_pago_estudiante p
            LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = p.periodo_academico_id
            LEFT JOIN sgetecba.carreras c ON c.id = p.carrera_id
            WHERE p.estudiante_id = :eid
              AND p.eliminado_en IS NULL
            ORDER BY pa.fecha_inicio DESC NULLS LAST, p.id DESC
        """),
        {"eid": estudiante_id},
    ).mappings().all()

    item_rows = db.execute(
        text("""
            SELECT
                ppi.id,
                ppi.plan_id,
                ppi.tipo,
                ppi.nro_cuota,
                ppi.descripcion,
                ppi.fecha_vencimiento,
                ppi.monto,
                ppi.monto_pagado,
                COALESCE(ppi.monto_beca, 0) AS monto_beca,
                COALESCE(ppi.monto_descuento, 0) AS monto_descuento,
                ppi.estado,
                ppi.orden,
                ppi.deuda_historica_id,
                ppi.observacion
            FROM sgetecba.plan_pago_items ppi
            JOIN sgetecba.planes_pago_estudiante p ON p.id = ppi.plan_id
            WHERE p.estudiante_id = :eid
              AND p.eliminado_en IS NULL
            ORDER BY ppi.plan_id, ppi.orden NULLS LAST, ppi.nro_cuota NULLS LAST, ppi.id
        """),
        {"eid": estudiante_id},
    ).mappings().all()

    items_por_plan: dict[int, list[dict[str, Any]]] = {}
    for item in item_rows:
        items_por_plan.setdefault(int(item["plan_id"]), []).append(dict(item))

    pagos_por_item: dict[int, list[dict[str, Any]]] = {}
    for pago in pagos:
        if pago.get("plan_item_id") is not None:
            pagos_por_item.setdefault(int(pago["plan_item_id"]), []).append(
                {
                    "pago_id": pago["id"],
                    "numero_recibo": pago["numero_recibo"],
                    "monto": pago["monto"],
                    "fecha_pago": pago["fecha_pago"],
                    "metodo_pago": pago["metodo_pago"],
                    "grupo_comprobante": pago["grupo_comprobante"],
                }
            )

    hoy = date.today()
    planes_out: list[dict[str, Any]] = []
    deudas: list[dict[str, Any]] = []
    total_deuda = 0.0
    total_cuotas_vencidas = 0
    total_monto_vencido = 0.0

    for p in plan_rows:
        plan_id = int(p["id"])
        total_plan = _num(p["total_plan"])
        total_pagado = _num(p["total_pagado"])
        total_beca = _num(p["total_beca"])
        total_descuento = _num(p["total_descuento"])
        saldo = _num(p["saldo"])
        monto_final = max(0.0, round(total_plan - total_beca - total_descuento, 2))
        if monto_final > 0.01:
            porcentaje_pagado = round(min(100.0, max(0.0, total_pagado / monto_final * 100)), 1)
        else:
            porcentaje_pagado = 100.0 if saldo <= 0.01 else 0.0

        if saldo <= 0.01:
            estado_display = "Al día"
        elif total_pagado > 0:
            estado_display = "Pago parcial"
        else:
            estado_display = "Pendiente de pago"

        periodo_fecha_inicio = _to_date(p.get("periodo_fecha_inicio"))
        gestion = str(
            p.get("periodo_anio")
            or (periodo_fecha_inicio.year if periodo_fecha_inicio else "")
            or ""
        )

        items_out: list[dict[str, Any]] = []
        cuotas_pendientes = 0
        cuotas_vencidas = 0
        monto_vencido = 0.0

        for it in items_por_plan.get(plan_id, []):
            monto = _num(it["monto"])
            pagado = _num(it["monto_pagado"])
            beca_item = _num(it["monto_beca"])
            descuento_item = _num(it["monto_descuento"])
            monto_final_item = max(0.0, round(monto - beca_item - descuento_item, 2))
            saldo_item = max(0.0, round(monto_final_item - pagado, 2))

            f_venc = _to_date(it["fecha_vencimiento"])
            vencida = bool(f_venc and f_venc < hoy and saldo_item > 0.01)
            dias_vencida = (hoy - f_venc).days if vencida and f_venc else 0

            if saldo_item <= 0.01 and (pagado > 0 or beca_item > 0 or descuento_item > 0 or monto <= 0.01):
                estado_item = "PAGADO"
            elif vencida:
                estado_item = "VENCIDO"
            elif pagado > 0 and saldo_item > 0.01:
                estado_item = "PARCIAL"
            else:
                estado_item = "PENDIENTE"

            if saldo_item > 0.01:
                cuotas_pendientes += 1
            if vencida:
                cuotas_vencidas += 1
                monto_vencido += saldo_item

            item_out = {
                "id": int(it["id"]),
                "plan_id": plan_id,
                "tipo": it["tipo"] or "",
                "nro_cuota": it["nro_cuota"],
                "descripcion": it["descripcion"] or f"Cuota {it['nro_cuota'] or ''}".strip(),
                "fecha_vencimiento": _iso(it["fecha_vencimiento"]),
                "monto": monto,
                "monto_pagado": pagado,
                "monto_beca": beca_item,
                "monto_descuento": descuento_item,
                "monto_final": monto_final_item,
                "saldo": saldo_item,
                "estado": estado_item,
                "vencida": vencida,
                "dias_vencida": dias_vencida,
                "deuda_historica_id": (
                    int(it["deuda_historica_id"])
                    if it.get("deuda_historica_id") is not None
                    else None
                ),
                "observacion": it["observacion"],
                "recibos": pagos_por_item.get(int(it["id"]), []),
            }
            items_out.append(item_out)

            if saldo_item > 0.01:
                deudas.append(
                    {
                        "tipo": "CUOTA",
                        "origen": "PLAN",
                        "plan_id": plan_id,
                        "item_id": int(it["id"]),
                        "periodo_nombre": p["periodo_nombre"] or "Sin Período",
                        "carrera_nombre": p["carrera_nombre"] or "Sin Carrera",
                        "concepto": item_out["descripcion"],
                        "fecha_vencimiento": item_out["fecha_vencimiento"],
                        "monto": monto,
                        "monto_final": monto_final_item,
                        "monto_pagado": pagado,
                        "monto_beca": beca_item,
                        "monto_descuento": descuento_item,
                        "saldo": saldo_item,
                        "estado": estado_item,
                        "vencida": vencida,
                        "dias_vencida": dias_vencida,
                    }
                )

        if saldo > 0.01:
            total_deuda += saldo
        total_cuotas_vencidas += cuotas_vencidas
        total_monto_vencido += monto_vencido

        planes_out.append(
            {
                "id": plan_id,
                "matriculacion_id": int(p["matriculacion_id"]) if p["matriculacion_id"] is not None else None,
                "periodo_id": int(p["periodo_id"]) if p["periodo_id"] is not None else None,
                "periodo_nombre": p["periodo_nombre"] or "Sin Período",
                "periodo_codigo": p["periodo_codigo"] or "",
                "periodo_actual": bool(p["periodo_actual"]),
                "gestion": gestion,
                "carrera_nombre": p["carrera_nombre"] or "Sin Carrera",
                "fecha_generacion": _iso(p["fecha_generacion"]),
                "total_plan": total_plan,
                "total_inicial": _num(p["total_inicial"]),
                "total_colegiatura": _num(p["total_colegiatura"]),
                "anticipo_aplicado": _num(p["anticipo_aplicado"]),
                "total_pagado": total_pagado,
                "total_beca": total_beca,
                "total_descuento": total_descuento,
                "monto_final": monto_final,
                "saldo": saldo,
                "porcentaje_pagado": porcentaje_pagado,
                "estado": p["estado"] or "PENDIENTE",
                "estado_display": estado_display,
                "observacion": p["observacion"],
                "cuotas_pendientes": cuotas_pendientes,
                "cuotas_vencidas": cuotas_vencidas,
                "monto_vencido": round(monto_vencido, 2),
                "total_cuotas": len(items_out),
                "items": items_out,
            }
        )

    # Deudas históricas (tabla independiente)
    deudas_historicas: list[dict[str, Any]] = []
    has_hist = bool(
        db.execute(text("SELECT to_regclass('sgetecba.deudas_historicas') IS NOT NULL")).scalar()
    )
    if has_hist:
        est_row = db.execute(
            text("SELECT TRIM(COALESCE(cedula_identidad, '')) AS ci FROM sgetecba.estudiantes WHERE id = :eid"),
            {"eid": estudiante_id},
        ).mappings().first()
        est_ci = str(est_row["ci"] or "").strip() if est_row else ""
        est_digits = "".join(ch for ch in est_ci if ch.isdigit())

        hist_rows = db.execute(
            text("""
                SELECT
                    dh.id,
                    dh.ci,
                    dh.nombre_completo,
                    dh.carrera,
                    dh.turno,
                    dh.gestion,
                    dh.regimen,
                    dh.plan_pago,
                    dh.cantidad_materias,
                    dh.estado_academico,
                    COALESCE(dh.deuda_pasada_2025, 0) AS deuda_pasada_2025,
                    COALESCE(dh.saldo_1_2026, 0) AS saldo_1_2026,
                    COALESCE(dh.saldo_2_2026, 0) AS saldo_2_2026,
                    COALESCE(dh.saldo, 0) AS saldo,
                    COALESCE(dh.monto_total, 0) AS monto_total,
                    COALESCE(dh.monto_pagado, 0) AS monto_pagado,
                    dh.observacion,
                    (
                        SELECT ppe.id
                        FROM sgetecba.plan_pago_items ppi
                        JOIN sgetecba.planes_pago_estudiante ppe ON ppe.id = ppi.plan_id
                        WHERE ppi.deuda_historica_id = dh.id AND ppe.eliminado_en IS NULL
                        ORDER BY ppe.id DESC LIMIT 1
                    ) AS plan_asignado_id
                FROM sgetecba.deudas_historicas dh
                WHERE COALESCE(dh.saldo, 0) > 0.01
                  AND (
                      dh.estudiante_id = :eid
                      OR (:est_ci <> '' AND UPPER(TRIM(dh.ci)) = UPPER(:est_ci))
                      OR (:est_digits <> '' AND regexp_replace(dh.ci, '[^0-9]', '', 'g') = :est_digits)
                  )
                ORDER BY dh.saldo DESC, dh.id DESC
            """),
            {"eid": estudiante_id, "est_ci": est_ci, "est_digits": est_digits},
        ).mappings().all()

        for hr in hist_rows:
            saldo_hist = _num(hr["saldo"])
            if saldo_hist <= 0.01:
                continue
            deuda_hist = {
                "id": int(hr["id"]),
                "origen": "HISTORICA",
                "ci": hr["ci"],
                "nombre_completo": hr["nombre_completo"],
                "carrera_nombre": hr["carrera"] or "Sin Carrera",
                "turno": hr["turno"] or "—",
                "gestion": hr["gestion"] or "—",
                "regimen": hr["regimen"] or "—",
                "plan_pago": hr["plan_pago"] or "—",
                "cantidad_materias": hr["cantidad_materias"],
                "estado_academico": hr["estado_academico"] or "INSCRITO",
                "deuda_pasada_2025": _num(hr["deuda_pasada_2025"]),
                "saldo_1_2026": _num(hr["saldo_1_2026"]),
                "saldo_2_2026": _num(hr["saldo_2_2026"]),
                "monto_total": _num(hr["monto_total"]),
                "monto_pagado": _num(hr["monto_pagado"]),
                "saldo": saldo_hist,
                "observacion": hr["observacion"] or "",
                "plan_asignado_id": (
                    int(hr["plan_asignado_id"]) if hr["plan_asignado_id"] is not None else None
                ),
            }
            deudas_historicas.append(deuda_hist)
            deudas.append(
                {
                    "tipo": "HISTORICA",
                    "origen": "HISTORICA",
                    "deuda_historica_id": int(hr["id"]),
                    "plan_id": deuda_hist["plan_asignado_id"],
                    "item_id": None,
                    "periodo_nombre": deuda_hist["gestion"],
                    "carrera_nombre": deuda_hist["carrera_nombre"],
                    "concepto": f"Deuda histórica {deuda_hist['gestion']} · {deuda_hist['plan_pago']}".strip(),
                    "fecha_vencimiento": None,
                    "monto": deuda_hist["monto_total"],
                    "monto_final": deuda_hist["monto_total"],
                    "monto_pagado": deuda_hist["monto_pagado"],
                    "monto_beca": 0.0,
                    "monto_descuento": 0.0,
                    "saldo": saldo_hist,
                    "estado": "HISTORICA" if deuda_hist["plan_asignado_id"] else "PENDIENTE",
                    "vencida": False,
                    "dias_vencida": 0,
                    "observacion": deuda_hist["observacion"],
                }
            )

    return (
        planes_out,
        deudas,
        deudas_historicas,
        round(total_deuda, 2),
        total_cuotas_vencidas,
        round(total_monto_vencido, 2),
    )


def _build_expediente(db: Session, estudiante_id: int) -> dict[str, Any]:
    estudiante = _cargar_estudiante(db, estudiante_id)

    gestiones_sistema = _cargar_historial_sistema(db, estudiante_id)
    gestiones_historicas = _cargar_historial_historico(
        db, estudiante_id, estudiante.get("cedula_identidad")
    )
    gestiones = gestiones_sistema + gestiones_historicas
    matriculaciones = _cargar_matriculaciones(db, estudiante_id)
    beca = _cargar_beca(db, estudiante_id)
    pagos = _cargar_pagos(db, estudiante_id)
    (
        planes_pago,
        deudas,
        deudas_historicas,
        total_deuda,
        cuotas_vencidas,
        monto_vencido,
    ) = _cargar_planes_y_deudas(db, estudiante_id, pagos)

    todas_materias = [m for g in gestiones for m in g["materias"]]
    resumen_academico = _resumen_materias(todas_materias)
    total_deuda_historica = round(
        float(sum(float(d["saldo"]) for d in deudas_historicas)), 2
    )

    return {
        "estudiante": estudiante,
        "resumen": {
            "promedio_general": resumen_academico["promedio"],
            "total_materias": resumen_academico["total_materias"],
            "aprobadas": resumen_academico["aprobadas"],
            "reprobadas": resumen_academico["reprobadas"],
            "sin_nota": resumen_academico["sin_nota"],
            "total_gestiones": len(gestiones),
            "tiene_deuda": total_deuda > 0.01 or total_deuda_historica > 0.01,
            "total_deuda": total_deuda,
            "total_deuda_historica": total_deuda_historica,
            "cuotas_vencidas": cuotas_vencidas,
            "monto_vencido": monto_vencido,
            "planes_count": len(planes_pago),
            "pagos_count": len(pagos),
            "becado": beca is not None,
            "beca_nombre": beca["tipo_beca_nombre"] if beca else None,
        },
        "gestiones": gestiones,
        "matriculaciones": matriculaciones,
        "planes_pago": planes_pago,
        "pagos": pagos,
        "deudas": deudas,
        "deudas_historicas": deudas_historicas,
        "beca": beca,
    }


@router.get("/estudiantes/{estudiante_id}/expediente")
def obtener_expediente_panel(
    estudiante_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*PANEL_ALUMNOS_ROLES)),
) -> dict[str, Any]:
    """Devuelve el expediente completo del estudiante para el Panel de Alumnos."""
    return _build_expediente(db, estudiante_id)


# ─────────────────────────────────────────────────────────────────────────────
# Exportaciones Excel
# ─────────────────────────────────────────────────────────────────────────────

def _style_header_row(ws, row: int, ncols: int) -> None:
    _ensure_xlsx()
    for col in range(1, ncols + 1):
        cell = ws.cell(row=row, column=col)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.border = _BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _write_body_row(ws, row: int, values: list[Any], ncols: int) -> None:
    _ensure_xlsx()
    for col in range(1, ncols + 1):
        value = values[col - 1] if col - 1 < len(values) else None
        cell = ws.cell(row=row, column=col, value=value)
        cell.font = _BODY_FONT
        cell.border = _BORDER
        cell.alignment = Alignment(vertical="top", wrap_text=True)


def _auto_widths(ws, min_width: int = 12, max_width: int = 52) -> None:
    _ensure_xlsx()
    for column_cells in ws.columns:
        letter = get_column_letter(column_cells[0].column)
        max_len = 0
        for cell in column_cells:
            if cell.value is not None:
                max_len = max(max_len, len(str(cell.value)))
        ws.column_dimensions[letter].width = min(max(min_width, max_len + 2), max_width)


def _safe_filename(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", (value or "").strip())
    return cleaned.strip("_") or "archivo"


def _save_workbook(wb: Workbook) -> BytesIO:
    _ensure_xlsx()
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


def _sheet_titles(ws, titulo: str, lines: list[str], ncols: int) -> int:
    _ensure_xlsx()
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
    cell = ws.cell(row=1, column=1, value=titulo)
    cell.font = _TITLE_FONT
    cell.alignment = Alignment(vertical="center")
    row = 2
    for line in lines:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
        c = ws.cell(row=row, column=1, value=line)
        c.font = _SUBTITLE_FONT
        row += 1
    return row + 1


def _exportar_notas_excel(
    expediente: dict[str, Any],
    periodo_id: int | None,
    gestion: str | None,
) -> tuple[bytes, str]:
    _ensure_xlsx()
    gestiones = expediente["gestiones"]
    if periodo_id is not None:
        seleccionadas = [
            g for g in gestiones
            if g["origen"] == "SISTEMA" and g.get("periodo_id") == periodo_id
        ]
    elif gestion:
        seleccionadas = [
            g for g in gestiones
            if g["origen"] == "HISTORICO" and g.get("gestion") == gestion
        ]
    else:
        seleccionadas = gestiones

    if not seleccionadas:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No hay notas registradas para la gestión seleccionada.",
        )

    est = expediente["estudiante"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Notas"

    etiquetas = ", ".join(g["label"] for g in seleccionadas)
    ncols = 10
    header_row = _sheet_titles(
        ws,
        "REGISTRO DE NOTAS — PANEL DE ALUMNOS",
        [
            f"Estudiante: {est.get('nombre_completo') or ''}",
            f"CI: {est.get('cedula_identidad') or '—'}   |   Código: {est.get('codigo_estudiante') or '—'}",
            f"Carrera: {est.get('carrera_nombre') or '—'}   |   Gestión/Período: {etiquetas}",
            f"Generado: {datetime.now().strftime('%d/%m/%Y %H:%M')}",
        ],
        ncols,
    )

    headers = [
        "Período / Gestión",
        "Código",
        "Asignatura",
        "Carrera",
        "Nivel",
        "Turno",
        "Grupo",
        "Detalle de notas",
        "Nota final",
        "Estado",
    ]
    for idx, header in enumerate(headers, start=1):
        ws.cell(row=header_row, column=idx, value=header)
    _style_header_row(ws, header_row, ncols)

    row_idx = header_row + 1
    for gestion_item in seleccionadas:
        for materia in gestion_item["materias"]:
            parciales = "; ".join(
                f"{c['tipo_nota']}: {c['valor']}"
                for c in (materia.get("calificaciones") or [])
            )
            if not parciales and materia.get("instancia") is not None:
                parciales = f"Instancia: {materia['instancia']}"
            values = [
                gestion_item["label"],
                materia.get("asignatura_codigo") or "—",
                materia.get("asignatura_nombre") or "—",
                materia.get("carrera_nombre") or "—",
                materia.get("nivel_nombre") or "—",
                materia.get("turno_nombre") or "—",
                materia.get("grupo_codigo") or "—",
                parciales or "—",
                materia.get("nota_final"),
                materia.get("estado") or "—",
            ]
            _write_body_row(ws, row_idx, values, ncols)
            row_idx += 1

    ws.freeze_panes = f"A{header_row + 1}"
    ws.auto_filter.ref = f"A{header_row}:{get_column_letter(ncols)}{max(row_idx - 1, header_row)}"
    _auto_widths(ws)

    codigo = _safe_filename(str(est.get("codigo_estudiante") or est.get("id") or "estudiante"))
    if periodo_id is not None:
        suffix = _safe_filename(seleccionadas[0]["label"])
    elif gestion:
        suffix = _safe_filename(gestion)
    else:
        suffix = "Todas"
    filename = f"Notas_{codigo}_{suffix}.xlsx"
    return _save_workbook(wb).getvalue(), filename


def _exportar_deudas_excel(expediente: dict[str, Any]) -> tuple[bytes, str]:
    _ensure_xlsx()
    est = expediente["estudiante"]
    resumen = expediente["resumen"]
    wb = Workbook()

    # Hoja Resumen
    ws_res = wb.active
    ws_res.title = "Resumen"
    row = _sheet_titles(
        ws_res,
        "REPORTE DE DEUDAS Y PLANES DE PAGO",
        [
            f"Estudiante: {est.get('nombre_completo') or ''}",
            f"CI: {est.get('cedula_identidad') or '—'}   |   Código: {est.get('codigo_estudiante') or '—'}",
            f"Carrera: {est.get('carrera_nombre') or '—'}   |   Estado: {est.get('estado_estudiante') or '—'}",
            f"Generado: {datetime.now().strftime('%d/%m/%Y %H:%M')}",
        ],
        ncols=2,
    )
    resumen_rows = [
        ("Deuda pendiente en planes de pago", resumen.get("total_deuda", 0.0)),
        ("Monto vencido", resumen.get("monto_vencido", 0.0)),
        ("Cuotas vencidas", resumen.get("cuotas_vencidas", 0)),
        ("Deuda histórica registrada", resumen.get("total_deuda_historica", 0.0)),
        ("Planes de pago registrados", resumen.get("planes_count", 0)),
        ("Pagos realizados", resumen.get("pagos_count", 0)),
    ]
    for label, value in resumen_rows:
        ws_res.cell(row=row, column=1, value=label).font = _BOLD_FONT
        ws_res.cell(row=row, column=1).border = _BORDER
        cell = ws_res.cell(row=row, column=2, value=value)
        cell.font = _BOLD_FONT
        cell.border = _BORDER
        cell.alignment = Alignment(horizontal="right")
        row += 1
    _auto_widths(ws_res, min_width=28, max_width=60)

    # Hoja Cuotas pendientes
    ws_deudas = wb.create_sheet("Cuotas pendientes")
    headers = [
        "Origen",
        "Período",
        "Carrera",
        "Concepto",
        "Vencimiento",
        "Monto",
        "Pagado",
        "Beca / Descuento",
        "Saldo",
        "Estado",
        "Días vencido",
    ]
    row = _sheet_titles(
        ws_deudas,
        "DEUDAS PENDIENTES",
        [
            f"Estudiante: {est.get('nombre_completo') or ''}   |   CI: {est.get('cedula_identidad') or '—'}",
            f"Total cuotas pendientes: {len(expediente['deudas'])}   |   Deuda en planes: {resumen.get('total_deuda', 0.0)}   |   Deuda histórica: {resumen.get('total_deuda_historica', 0.0)}",
        ],
        len(headers),
    )
    for idx, header in enumerate(headers, start=1):
        ws_deudas.cell(row=row, column=idx, value=header)
    _style_header_row(ws_deudas, row, len(headers))
    row += 1
    if not expediente["deudas"]:
        _write_body_row(ws_deudas, row, ["Sin deudas pendientes registradas."], len(headers))
        row += 1
    for deuda in expediente["deudas"]:
        values = [
            "DEUDA HISTÓRICA" if deuda["origen"] == "HISTORICA" else "PLAN DE PAGO",
            deuda.get("periodo_nombre") or "—",
            deuda.get("carrera_nombre") or "—",
            deuda.get("concepto") or "—",
            deuda.get("fecha_vencimiento") or "—",
            deuda.get("monto", 0.0),
            deuda.get("monto_pagado", 0.0),
            round(
                float(deuda.get("monto_beca") or 0) + float(deuda.get("monto_descuento") or 0),
                2,
            ),
            deuda.get("saldo", 0.0),
            deuda.get("estado") or "—",
            deuda.get("dias_vencida") or "—",
        ]
        _write_body_row(ws_deudas, row, values, len(headers))
        row += 1
    ws_deudas.freeze_panes = "A6"
    _auto_widths(ws_deudas)

    # Hoja Planes de pago
    ws_planes = wb.create_sheet("Planes de pago")
    headers_planes = [
        "Período",
        "Gestión",
        "Carrera",
        "Total plan",
        "Beca / Descuento",
        "Pagado",
        "Saldo",
        "Cuotas pendientes",
        "Cuotas vencidas",
        "Monto vencido",
        "Estado",
        "Fecha generación",
    ]
    row = _sheet_titles(
        ws_planes,
        "PLANES DE PAGO",
        [
            f"Estudiante: {est.get('nombre_completo') or ''}   |   CI: {est.get('cedula_identidad') or '—'}",
        ],
        len(headers_planes),
    )
    for idx, header in enumerate(headers_planes, start=1):
        ws_planes.cell(row=row, column=idx, value=header)
    _style_header_row(ws_planes, row, len(headers_planes))
    row += 1
    if not expediente["planes_pago"]:
        _write_body_row(ws_planes, row, ["Sin planes de pago registrados."], len(headers_planes))
        row += 1
    for plan in expediente["planes_pago"]:
        values = [
            plan.get("periodo_nombre") or "—",
            plan.get("gestion") or "—",
            plan.get("carrera_nombre") or "—",
            plan.get("total_plan", 0.0),
            round(float(plan.get("total_beca") or 0) + float(plan.get("total_descuento") or 0), 2),
            plan.get("total_pagado", 0.0),
            plan.get("saldo", 0.0),
            plan.get("cuotas_pendientes", 0),
            plan.get("cuotas_vencidas", 0),
            plan.get("monto_vencido", 0.0),
            plan.get("estado_display") or plan.get("estado") or "—",
            plan.get("fecha_generacion") or "—",
        ]
        _write_body_row(ws_planes, row, values, len(headers_planes))
        row += 1
    ws_planes.freeze_panes = "A6"
    _auto_widths(ws_planes)

    # Hoja Pagos
    ws_pagos = wb.create_sheet("Pagos realizados")
    headers_pagos = [
        "Recibo",
        "Fecha",
        "Concepto",
        "Descripción",
        "Período",
        "Método",
        "Monto",
        "Estado",
    ]
    row = _sheet_titles(
        ws_pagos,
        "HISTORIAL DE PAGOS",
        [
            f"Estudiante: {est.get('nombre_completo') or ''}   |   CI: {est.get('cedula_identidad') or '—'}",
        ],
        len(headers_pagos),
    )
    for idx, header in enumerate(headers_pagos, start=1):
        ws_pagos.cell(row=row, column=idx, value=header)
    _style_header_row(ws_pagos, row, len(headers_pagos))
    row += 1
    if not expediente["pagos"]:
        _write_body_row(ws_pagos, row, ["Sin pagos registrados."], len(headers_pagos))
        row += 1
    for pago in expediente["pagos"]:
        values = [
            pago.get("numero_recibo") or "—",
            pago.get("fecha_pago") or "—",
            pago.get("concepto") or "—",
            pago.get("descripcion") or "—",
            pago.get("periodo_nombre") or "—",
            pago.get("metodo_pago") or "—",
            pago.get("monto", 0.0),
            pago.get("estado") or "—",
        ]
        _write_body_row(ws_pagos, row, values, len(headers_pagos))
        row += 1
    ws_pagos.freeze_panes = "A6"
    _auto_widths(ws_pagos)

    codigo = _safe_filename(str(est.get("codigo_estudiante") or est.get("id") or "estudiante"))
    fecha = date.today().strftime("%Y%m%d")
    filename = f"Deudas_{codigo}_{fecha}.xlsx"
    return _save_workbook(wb).getvalue(), filename


@router.get("/estudiantes/{estudiante_id}/exportar-notas")
def exportar_notas_panel(
    estudiante_id: int,
    periodo_id: int | None = Query(default=None),
    gestion: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*PANEL_ALUMNOS_ROLES)),
) -> Response:
    """Exporta en Excel las notas del estudiante (de una gestión o de todas)."""
    expediente = _build_expediente(db, estudiante_id)
    contenido, filename = _exportar_notas_excel(expediente, periodo_id, gestion)
    return Response(
        content=contenido,
        media_type=_XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/estudiantes/{estudiante_id}/exportar-deudas")
def exportar_deudas_panel(
    estudiante_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*PANEL_ALUMNOS_ROLES)),
) -> Response:
    """Exporta en Excel las deudas, planes de pago y pagos del estudiante."""
    expediente = _build_expediente(db, estudiante_id)
    contenido, filename = _exportar_deudas_excel(expediente)
    return Response(
        content=contenido,
        media_type=_XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
