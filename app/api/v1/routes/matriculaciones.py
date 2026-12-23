import json
import os
import re
from datetime import date
from math import ceil

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, INSCRIPTION_ROLES
from app.crud.estudiantes_crud import _UPLOADS_BASE, _resolve_fotos
from app.realtime.service import ACADEMIC_ROLE_CODES, emit_entity_event
from app.schemas.common import (
    EstadoInscripcionRead,
    EstudianteDropdown,
    MateriaInscritaItem,
    MatriculacionCreate,
    MatriculacionInscribir,
    MatriculacionRead,
    MatriculacionUpdate,
    OfertaAsignaturaDropdown,
    PageMeta,
    PaginatedResponse,
)

router = APIRouter()

_SELECT_MATRICULACION = """
    SELECT
        i.id,
        i.fecha_inscripcion         AS fecha_registro,
        i.estado_inscripcion_id,
        ei.nombre                   AS estado_inscripcion_nombre,
        i.activo,
        e.id                        AS estudiante_id,
        e.nombre_completo           AS estudiante_nombre,
        COALESCE(i.codigo_estudiante_origen, e.codigo_estudiante, i.cedula_identidad_origen, '') AS codigo_estudiante,
        asig.nombre                 AS asignatura_nombre,
        c.nombre                    AS carrera_nombre,
        COALESCE(pa.nombre, CAST(oa.periodo_academico_id AS TEXT)) AS periodo,
        CAST(oa.nivel_academico_id AS TEXT) AS nivel_texto,
        oa.id                       AS oferta_asignatura_id,
        i.matriculacion_id,
        m.numero_matricula
    FROM sgetecba.inscripciones i
    JOIN sgetecba.estudiantes e         ON e.id = i.estudiante_id
                                        AND e.eliminado_en IS NULL
    JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
    JOIN sgetecba.asignaturas asig      ON asig.id = oa.asignatura_id
    LEFT JOIN sgetecba.carreras c       ON c.id = oa.carrera_id
    LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
    LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
    LEFT JOIN sgetecba.matriculaciones m ON m.id = i.matriculacion_id
    WHERE i.eliminado_en IS NULL
"""

_SELECT_MATRICULA_CABECERA = """
    SELECT
        m.id,
        m.id                        AS matriculacion_id,
        m.numero_matricula,
        m.fecha_matricula           AS fecha_registro,
        m.activo,
        m.tipo_inscripcion,
        e.id                        AS estudiante_id,
        e.nombre_completo           AS estudiante_nombre,
        COALESCE(e.codigo_estudiante, e.cedula_identidad, '') AS codigo_estudiante,
        c.id                        AS carrera_id,
        c.nombre                    AS carrera_nombre,
        pa.id                       AS periodo_academico_id,
        pa.nombre                   AS periodo,
        COALESCE(ep.nombre, 'PENDIENTE') AS estado_pago_nombre,
        COUNT(i.id)                 AS total_materias,
        COALESCE(
            json_agg(
                json_build_object(
                    'id', i.id,
                    'asignatura_id', oa.asignatura_id,
                    'asignatura_nombre', asig.nombre,
                    'asignatura_codigo', asig.codigo,
                    'estado', ei.nombre
                )
                ORDER BY asig.nombre
            ) FILTER (WHERE i.id IS NOT NULL),
            '[]'::json
        ) AS materias
    FROM sgetecba.matriculaciones m
    JOIN sgetecba.estudiantes e          ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
    JOIN sgetecba.carreras c             ON c.id = m.carrera_id AND c.eliminado_en IS NULL
    JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
    LEFT JOIN sgetecba.estados_pago ep   ON ep.id = m.estado_pago_id
    LEFT JOIN sgetecba.inscripciones i   ON i.matriculacion_id = m.id AND i.eliminado_en IS NULL
    LEFT JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
    LEFT JOIN sgetecba.asignaturas asig  ON asig.id = oa.asignatura_id
    LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
    WHERE m.eliminado_en IS NULL
"""


def _row_to_read(row: dict) -> MatriculacionRead:
    materias_data = row.get("materias")
    if isinstance(materias_data, str):
        try:
            materias_list = json.loads(materias_data)
        except Exception:
            materias_list = []
    elif isinstance(materias_data, list):
        materias_list = materias_data
    else:
        materias_list = []

    total_mat = row.get("total_materias")
    if total_mat is None:
        total_mat = len(materias_list)

    asig_nombre = row.get("asignatura_nombre") or ""
    if not asig_nombre and materias_list:
        asig_nombre = ", ".join(m.get("asignatura_nombre", "") for m in materias_list[:2])
        if len(materias_list) > 2:
            asig_nombre += f" y {len(materias_list) - 2} más"
    elif not asig_nombre and total_mat > 0:
        asig_nombre = f"{total_mat} materias"

    return MatriculacionRead(
        id=row["id"],
        fecha_registro=row.get("fecha_registro"),
        estado_inscripcion_id=row.get("estado_inscripcion_id"),
        estado_inscripcion_nombre=row.get("estado_inscripcion_nombre") or row.get("tipo_inscripcion") or "Activo",
        activo=bool(row.get("activo", True)),
        estudiante_id=row["estudiante_id"],
        estudiante_nombre=row["estudiante_nombre"] or "",
        codigo_estudiante=row.get("codigo_estudiante") or "",
        asignatura_nombre=asig_nombre,
        carrera_id=row.get("carrera_id"),
        carrera_nombre=row.get("carrera_nombre"),
        periodo_academico_id=row.get("periodo_academico_id"),
        periodo=row.get("periodo") or "",
        nivel_texto=str(row.get("nivel_texto") or ""),
        oferta_asignatura_id=row.get("oferta_asignatura_id"),
        matriculacion_id=row.get("matriculacion_id") or row["id"],
        numero_matricula=row.get("numero_matricula"),
        tipo_inscripcion=row.get("tipo_inscripcion"),
        estado_pago_nombre=row.get("estado_pago_nombre"),
        total_materias=total_mat,
        materias=[MateriaInscritaItem(**m) for m in materias_list],
    )


@router.get("", response_model=PaginatedResponse[MatriculacionRead])
def get_matriculaciones(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=500),
    estudiante_id: int | None = Query(default=None),
    oferta_asignatura_id: int | None = Query(default=None),
    carrera_id: int | None = Query(default=None),
    cursos_libres: bool = Query(default=False),
    periodo_academico_id: int | None = Query(default=None),
    fecha_desde: str | None = Query(default=None),
    fecha_hasta: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> PaginatedResponse[MatriculacionRead]:
    extra = ""
    params: dict = {}

    if estudiante_id is not None:
        extra += " AND m.estudiante_id = :estudiante_id"
        params["estudiante_id"] = estudiante_id

    if oferta_asignatura_id is not None:
        extra += " AND EXISTS (SELECT 1 FROM sgetecba.inscripciones inc WHERE inc.matriculacion_id = m.id AND inc.oferta_asignatura_id = :oferta_asignatura_id AND inc.eliminado_en IS NULL)"
        params["oferta_asignatura_id"] = oferta_asignatura_id

    if carrera_id is not None:
        extra += " AND m.carrera_id = :carrera_id"
        params["carrera_id"] = carrera_id

    if periodo_academico_id is not None:
        extra += " AND m.periodo_academico_id = :periodo_academico_id"
        params["periodo_academico_id"] = periodo_academico_id

    if fecha_desde:
        extra += " AND m.fecha_matricula >= :fecha_desde"
        params["fecha_desde"] = fecha_desde

    if fecha_hasta:
        extra += " AND m.fecha_matricula <= :fecha_hasta"
        params["fecha_hasta"] = fecha_hasta

    if search:
        extra += """ AND (
            LOWER(e.nombre_completo) LIKE LOWER(:search_pat)
            OR e.cedula_identidad LIKE :search_pat
            OR LOWER(COALESCE(e.codigo_estudiante, '')) LIKE LOWER(:search_pat)
            OR LOWER(COALESCE(m.numero_matricula, '')) LIKE LOWER(:search_pat)
            OR LOWER(c.nombre) LIKE LOWER(:search_pat)
            OR EXISTS (
                SELECT 1 FROM sgetecba.inscripciones i2
                JOIN sgetecba.ofertas_asignaturas oa2 ON oa2.id = i2.oferta_asignatura_id
                JOIN sgetecba.asignaturas a2 ON a2.id = oa2.asignatura_id
                WHERE i2.matriculacion_id = m.id AND i2.eliminado_en IS NULL
                  AND LOWER(a2.nombre) LIKE LOWER(:search_pat)
            )
        )"""
        params["search_pat"] = f"%{search}%"

    count_query = f"""
        SELECT COUNT(*) FROM sgetecba.matriculaciones m
        JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
        JOIN sgetecba.carreras c ON c.id = m.carrera_id AND c.eliminado_en IS NULL
        JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
        WHERE m.eliminado_en IS NULL{extra}
    """

    total = db.execute(text(count_query), params).scalar() or 0
    total_pages = ceil(total / page_size) if total else 0

    params["offset"] = (page - 1) * page_size
    params["limit"] = page_size

    rows = db.execute(
        text(
            f"{_SELECT_MATRICULA_CABECERA}{extra} "
            f"GROUP BY m.id, e.id, c.id, pa.id, ep.nombre "
            f"ORDER BY m.fecha_matricula DESC, m.id DESC "
            f"OFFSET :offset LIMIT :limit"
        ),
        params,
    ).mappings().all()

    return PaginatedResponse(
        items=[_row_to_read(dict(r)) for r in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=total_pages),
    )


@router.get("/catalogos/estados", response_model=list[EstadoInscripcionRead])
def get_estados_inscripcion(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> list[EstadoInscripcionRead]:
    rows = db.execute(
        text("SELECT id, nombre FROM sgetecba.estados_inscripcion ORDER BY id")
    ).mappings().all()
    return [EstadoInscripcionRead(id=row["id"], nombre=row["nombre"]) for row in rows]


@router.get("/catalogos/estudiantes", response_model=list[EstudianteDropdown])
def get_estudiantes_dropdown(
    q: str = Query(default="", max_length=100),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> list[EstudianteDropdown]:
    rows = db.execute(
        text("""
            SELECT e.id, e.nombre_completo, e.cedula_identidad, e.codigo_estudiante,
                   ee.nombre AS estado_estudiante,
                   c.nombre  AS carrera_nombre
            FROM sgetecba.estudiantes e
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            LEFT JOIN sgetecba.carreras c ON c.id = e.carrera_id
            WHERE e.eliminado_en IS NULL AND e.activo = TRUE
              AND (
                :q = ''
                OR LOWER(e.nombre_completo) LIKE LOWER(:pattern)
                OR e.cedula_identidad LIKE :pattern
                OR LOWER(COALESCE(e.codigo_estudiante, '')) LIKE LOWER(:pattern)
              )
            ORDER BY e.nombre_completo
            LIMIT 50
        """),
        {"q": q, "pattern": f"%{q}%"},
    ).mappings().all()

    items: list[EstudianteDropdown] = []
    for row in rows:
        foto_perfil, _, _ = _resolve_fotos(int(row["id"]))
        items.append(
            EstudianteDropdown(
                id=row["id"],
                nombre_completo=row["nombre_completo"] or "",
                cedula_identidad=row.get("cedula_identidad"),
                codigo_estudiante=row.get("codigo_estudiante"),
                foto_perfil_url=foto_perfil,
                estado_estudiante=row.get("estado_estudiante"),
                carrera_nombre=row.get("carrera_nombre"),
            )
        )
    return items


@router.get("/catalogos/ofertas", response_model=list[OfertaAsignaturaDropdown])
def get_ofertas_dropdown(
    carrera_id: int | None = Query(default=None),
    cursos_libres: bool = Query(default=False),
    periodo_activo: bool = Query(default=False),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> list[OfertaAsignaturaDropdown]:
    extra = ""
    params: dict = {}

    if cursos_libres:
        extra += " AND oa.carrera_id IS NULL"
    elif carrera_id is not None:
        extra += " AND oa.carrera_id = :carrera_id"
        params["carrera_id"] = carrera_id

    if periodo_activo:
        extra += " AND pa.activo = TRUE"

    rows = db.execute(
        text(f"""
            SELECT
                oa.id,
                asig.nombre || ' - ' || COALESCE(c.nombre, 'Sin carrera')
                    || COALESCE(' [' || pa.nombre || ']', '') AS label
            FROM sgetecba.ofertas_asignaturas oa
            JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
                AND asig.activo = TRUE
            LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
            LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
            WHERE oa.eliminado_en IS NULL AND oa.activo = TRUE{extra}
            ORDER BY asig.nombre
            LIMIT 200
        """),
        params,
    ).mappings().all()
    return [
        OfertaAsignaturaDropdown(id=row["id"], label=row["label"] or f"Oferta #{row['id']}")
        for row in rows
    ]


@router.get("/catalogos/carreras-por-estudiante")
def carreras_por_estudiante(
    estudiante_id: int = Query(...),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> list[dict]:
    rows = db.execute(text("""
        SELECT c.id, c.nombre
        FROM sgetecba.inscripciones i
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
        JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        WHERE i.estudiante_id = :eid
          AND i.eliminado_en IS NULL
          AND c.eliminado_en IS NULL
        UNION
        SELECT c.id, c.nombre
        FROM sgetecba.estudiantes e
        JOIN sgetecba.carreras c ON c.id = e.carrera_id
        WHERE e.id = :eid
          AND e.eliminado_en IS NULL
          AND c.eliminado_en IS NULL
        ORDER BY nombre
    """), {"eid": estudiante_id}).mappings().all()
    return [dict(r) for r in rows]


@router.get("/estudiantes/{estudiante_id}/ficha-matricula")
def ficha_matricula_estudiante(
    estudiante_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> dict:
    """Devuelve condición de beca y el historial académico del estudiante agrupado por gestión y carrera."""
    from app.services.rendimiento_academico_service import calcular_aprobado

    est = db.execute(text("""
        SELECT e.id, e.nombre_completo, e.cedula_identidad, e.codigo_estudiante,
               e.carrera_id, c.nombre AS carrera_nombre,
               ee.codigo AS estado_codigo, ee.nombre AS estado_estudiante
        FROM sgetecba.estudiantes e
        LEFT JOIN sgetecba.carreras c ON c.id = e.carrera_id
        LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        WHERE e.id = :eid AND e.eliminado_en IS NULL
    """), {"eid": estudiante_id}).mappings().first()
    if not est:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Estudiante no encontrado.")

    beca_row = db.execute(text("""
        SELECT be.id, be.tipo_beca_id, tb.nombre AS tipo_beca_nombre,
               tb.codigo AS tipo_beca_codigo,
               COALESCE(
                   be.condicion,
                   CASE tb.codigo
                       WHEN 'SOCIAL_GOBIERNO' THEN 'BECADO'
                       WHEN 'INSTITUCIONAL' THEN 'BECADO_INSTITUCIONAL'
                       ELSE 'BECADO'
                   END
               ) AS condicion,
               COALESCE(be.porcentaje_real, tb.porcentaje_descuento, 0) AS porcentaje_real,
               be.carrera_id, c.nombre AS carrera_nombre,
               be.periodo_academico_id, pa.nombre AS periodo_nombre,
               be.observacion, be.documento_pendiente,
               be.documento_url, be.carta_respaldo_url, be.version, be.creado_en,
               EXISTS (
                   SELECT 1 FROM sgetecba.beca_aplicaciones ba WHERE ba.beca_id = be.id
               ) AS aplicada_en_plan
        FROM sgetecba.becas_estudiante be
        JOIN sgetecba.tipos_beca tb ON tb.id = be.tipo_beca_id
        LEFT JOIN sgetecba.carreras c ON c.id = be.carrera_id
        LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = be.periodo_academico_id
        WHERE be.estudiante_id = :eid AND be.activo = true AND be.eliminado_en IS NULL
        ORDER BY be.creado_en DESC NULLS LAST, be.id DESC
        LIMIT 1
    """), {"eid": estudiante_id}).mappings().first()

    beca = None
    if beca_row:
        documento_url = beca_row.get("carta_respaldo_url") or beca_row.get("documento_url")
        beca = {
            "id": int(beca_row["id"]),
            "tipo_beca_id": int(beca_row["tipo_beca_id"]),
            "tipo_beca_nombre": beca_row["tipo_beca_nombre"],
            "tipo_beca_codigo": beca_row.get("tipo_beca_codigo"),
            "condicion": beca_row.get("condicion") or "BECADO",
            "porcentaje_real": float(beca_row.get("porcentaje_real") or 0),
            "carrera_id": beca_row.get("carrera_id"),
            "carrera_nombre": beca_row.get("carrera_nombre"),
            "periodo_academico_id": beca_row.get("periodo_academico_id"),
            "periodo_nombre": beca_row.get("periodo_nombre"),
            "observacion": beca_row.get("observacion"),
            "documento_url": documento_url,
            "carta_respaldo_url": beca_row.get("carta_respaldo_url"),
            "documento_pendiente": bool(beca_row.get("documento_pendiente")),
            "version": int(beca_row.get("version") or 1),
            "creado_en": str(beca_row["creado_en"]) if beca_row.get("creado_en") else None,
            "aplicada_en_plan": bool(beca_row.get("aplicada_en_plan")),
        }

    tiene_desglose = bool(
        db.execute(text("SELECT to_regclass('sgetecba.desglose_notas') IS NOT NULL")).scalar()
    )
    if tiene_desglose:
        join_desglose = """
            LEFT JOIN sgetecba.desglose_notas dn
                ON dn.oferta_asignatura_id = oa.id
               AND dn.estudiante_id = i.estudiante_id
        """
        nota_desglose_sql = "dn.nota_final"
    else:
        join_desglose = ""
        nota_desglose_sql = "NULL::double precision"

    rows = db.execute(text(f"""
        SELECT
            i.id                                         AS inscripcion_id,
            oa.id                                        AS oferta_asignatura_id,
            oa.periodo_academico_id                      AS periodo_id,
            COALESCE(pa.codigo, '')                      AS periodo_codigo,
            COALESCE(pa.nombre, 'Sin Período')           AS periodo_nombre,
            COALESCE(pa.activo, false)                   AS periodo_activo,
            COALESCE(pa.actual, false)                   AS periodo_actual,
            pa.fecha_inicio                              AS fecha_inicio,
            pa.fecha_fin                                 AS fecha_fin,
            oa.carrera_id                                AS carrera_id,
            COALESCE(c.nombre, 'Sin Carrera')            AS carrera_nombre,
            a.id                                         AS asignatura_id,
            COALESCE(a.codigo, '')                       AS asignatura_codigo,
            COALESCE(a.nombre, 'Sin Asignatura')         AS asignatura_nombre,
            COALESCE(na.nombre, '')                      AS nivel_nombre,
            COALESCE(t.nombre, '')                       AS turno_nombre,
            COALESCE(g.codigo, g.nombre, '')             AS grupo_codigo,
            {nota_desglose_sql}                          AS nota_desglose,
            cal.valor                                    AS nota_calificacion,
            cal.tipo_nota                                AS tipo_calificacion
        FROM sgetecba.inscripciones i
        JOIN sgetecba.ofertas_asignaturas oa
            ON oa.id = i.oferta_asignatura_id AND oa.eliminado_en IS NULL
        JOIN sgetecba.asignaturas a
            ON a.id = oa.asignatura_id
        LEFT JOIN sgetecba.periodos_academicos pa
            ON pa.id = oa.periodo_academico_id AND pa.eliminado_en IS NULL
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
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
    """), {"eid": estudiante_id}).mappings().all()

    def _resumen(materias: list[dict]) -> dict:
        total = len(materias)
        con_nota = [m for m in materias if m["nota_final"] is not None]
        aprobadas = sum(1 for m in materias if m["aprobado"] is True)
        reprobadas = sum(1 for m in materias if m["aprobado"] is False)
        notas = [float(m["nota_final"]) for m in con_nota]
        promedio = round(sum(notas) / len(notas), 1) if notas else None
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

    periodos_map: dict[int, dict] = {}
    for r in rows:
        carrera_nombre = r["carrera_nombre"] or "Sin Carrera"
        asignatura_nombre = r["asignatura_nombre"] or "Sin Asignatura"
        nota_raw = (
            r["nota_calificacion"]
            if r["nota_calificacion"] is not None
            else r["nota_desglose"]
        )
        nota = float(nota_raw) if nota_raw is not None else None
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

        materia = {
            "inscripcion_id": int(r["inscripcion_id"]),
            "oferta_asignatura_id": int(r["oferta_asignatura_id"]),
            "asignatura_id": int(r["asignatura_id"]),
            "asignatura_codigo": (r["asignatura_codigo"] or "").strip(),
            "asignatura_nombre": asignatura_nombre,
            "nivel_nombre": (r["nivel_nombre"] or "").strip(),
            "turno_nombre": (r["turno_nombre"] or "").strip(),
            "grupo_codigo": (r["grupo_codigo"] or "").strip(),
            "nota_final": nota,
            "tipo_nota": tipo_nota,
            "aprobado": aprobado,
            "estado": estado,
        }

        pid = int(r["periodo_id"]) if r["periodo_id"] is not None else 0
        if pid not in periodos_map:
            fi = r["fecha_inicio"]
            ff = r["fecha_fin"]
            periodos_map[pid] = {
                "periodo_id": pid,
                "periodo_codigo": (r["periodo_codigo"] or "").strip(),
                "periodo_nombre": r["periodo_nombre"] or "Sin Período",
                "periodo_activo": bool(r["periodo_activo"]),
                "periodo_actual": bool(r["periodo_actual"]),
                "fecha_inicio": str(fi) if fi else None,
                "fecha_fin": str(ff) if ff else None,
                "carreras_map": {},
            }
        gestion = periodos_map[pid]

        cid = r["carrera_id"] if r["carrera_id"] is not None else 0
        if cid not in gestion["carreras_map"]:
            gestion["carreras_map"][cid] = {
                "carrera_id": r["carrera_id"],
                "carrera_nombre": carrera_nombre,
                "materias": [],
            }
        gestion["carreras_map"][cid]["materias"].append(materia)

    gestiones: list[dict] = []
    for gestion in periodos_map.values():
        carreras_map = gestion.pop("carreras_map")
        carreras = []
        todas_materias: list[dict] = []
        for car in carreras_map.values():
            car["materias"].sort(
                key=lambda m: (m["asignatura_codigo"] or "ZZZZ", m["asignatura_nombre"])
            )
            car["resumen"] = _resumen(car["materias"])
            todas_materias.extend(car["materias"])
            carreras.append(car)
        carreras.sort(key=lambda c: (c["carrera_nombre"] or ""))
        gestion["carreras"] = carreras
        gestion["resumen"] = _resumen(todas_materias)
        gestiones.append(gestion)

    gestiones.sort(
        key=lambda g: (g["fecha_inicio"] or "", g["periodo_id"]),
        reverse=True,
    )

    # Notas históricas importadas (sgetecba.notas_finales) que no tienen inscripción
    # en el sistema. Se agrupan por gestión y carrera para mostrarlas en la ficha.
    ci_est = (est.get("cedula_identidad") or "").strip()
    hist_rows = db.execute(text("""
        SELECT
            nf.id,
            nf.asignatura_id,
            nf.carrera_id,
            COALESCE(a.nombre, nf.cod_subject, 'Sin Asignatura') AS asignatura_nombre,
            COALESCE(a.codigo, nf.cod_subject, '')               AS asignatura_codigo,
            COALESCE(c.nombre, nf.cod_career, :carrera_default, 'Sin Carrera') AS carrera_nombre,
            COALESCE(NULLIF(TRIM(nf.gestion), ''), 'Histórico')  AS gestion,
            nf.nota_final,
            nf.estado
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
        ORDER BY nf.id
    """), {
        "eid": estudiante_id,
        "ci": ci_est,
        "carrera_default": est.get("carrera_nombre") or "Sin Carrera",
    }).mappings().all()

    hist_map: dict[str, dict] = {}
    for r in hist_rows:
        gestion_label = str(r["gestion"] or "Histórico").strip() or "Histórico"
        asignatura_nombre = r["asignatura_nombre"] or "Sin Asignatura"
        carrera_nombre = r["carrera_nombre"] or "Sin Carrera"
        nota = float(r["nota_final"]) if r["nota_final"] is not None else None
        estado_nf = str(r["estado"] or "").strip().upper()
        if estado_nf == "APROBADO":
            aprobado: bool | None = True
        elif estado_nf in {"REPROBADO", "ABANDONO"}:
            aprobado = False
        elif nota is not None:
            aprobado = calcular_aprobado(nota, carrera_nombre, asignatura_nombre)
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

        if gestion_label not in hist_map:
            hist_map[gestion_label] = {
                "periodo_id": 0,
                "periodo_codigo": gestion_label,
                "periodo_nombre": gestion_label,
                "periodo_activo": False,
                "periodo_actual": False,
                "fecha_inicio": None,
                "fecha_fin": None,
                "carreras_map": {},
            }
        gestion = hist_map[gestion_label]

        carrera_id = (
            r["carrera_id"]
            if r["carrera_id"] is not None
            else (est.get("carrera_id") if est.get("carrera_id") is not None else 0)
        )
        if carrera_id not in gestion["carreras_map"]:
            gestion["carreras_map"][carrera_id] = {
                "carrera_id": r["carrera_id"] if r["carrera_id"] is not None else est.get("carrera_id"),
                "carrera_nombre": carrera_nombre,
                "materias": [],
            }
        gestion["carreras_map"][carrera_id]["materias"].append({
            "inscripcion_id": -int(r["id"]),
            "oferta_asignatura_id": 0,
            "asignatura_id": (
                int(r["asignatura_id"])
                if r["asignatura_id"] is not None
                else -int(r["id"])
            ),
            "asignatura_codigo": (r["asignatura_codigo"] or "").strip(),
            "asignatura_nombre": asignatura_nombre,
            "nivel_nombre": "Histórico",
            "turno_nombre": "",
            "grupo_codigo": "",
            "nota_final": nota,
            "tipo_nota": "HISTORICO",
            "aprobado": aprobado,
            "estado": estado,
        })

    def _clave_gestion_historica(label: str) -> tuple[int, int]:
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

    hist_gestiones = sorted(
        hist_map.items(),
        key=lambda item: _clave_gestion_historica(item[0]),
        reverse=True,
    )
    for idx, (_, gestion) in enumerate(hist_gestiones):
        carreras_map = gestion.pop("carreras_map")
        carreras = []
        todas_materias = []
        for car in carreras_map.values():
            car["materias"].sort(
                key=lambda m: (m["asignatura_codigo"] or "ZZZZ", m["asignatura_nombre"])
            )
            car["resumen"] = _resumen(car["materias"])
            todas_materias.extend(car["materias"])
            carreras.append(car)
        carreras.sort(key=lambda c: (c["carrera_nombre"] or ""))
        gestion["periodo_id"] = -(idx + 1)
        gestion["carreras"] = carreras
        gestion["resumen"] = _resumen(todas_materias)
        gestiones.append(gestion)

    return {
        "estudiante": {
            "id": int(est["id"]),
            "nombre_completo": est["nombre_completo"],
            "cedula_identidad": est.get("cedula_identidad"),
            "codigo_estudiante": est.get("codigo_estudiante"),
            "carrera_id": est.get("carrera_id"),
            "carrera_nombre": est.get("carrera_nombre"),
            "estado_codigo": est.get("estado_codigo"),
            "estado_estudiante": est.get("estado_estudiante"),
        },
        "es_becado": beca is not None,
        "condicion": "BECADO" if beca is not None else "REGULAR",
        "beca": beca,
        "gestiones": gestiones,
        "total_gestiones": len(gestiones),
    }


@router.get("/catalogos/carreras-activas")
def carreras_activas(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> list[dict]:
    """Carreras activas con pensum en la malla vigente, con sus niveles."""
    malla_id = db.execute(
        text("SELECT id FROM sgetecba.mallas_curriculares WHERE activo = TRUE ORDER BY id DESC LIMIT 1")
    ).scalar()
    if not malla_id:
        return []

    rows = db.execute(text("""
        SELECT c.id, c.codigo, c.nombre,
               f.nombre  AS facultad,
               ma.nombre AS modalidad,
               COUNT(DISTINCT p.asignatura_id) AS total_materias
        FROM sgetecba.carreras c
        JOIN sgetecba.pensum p ON p.carrera_id = c.id
            AND p.malla_id = :mid AND p.eliminado_en IS NULL
        LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id
        LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = c.modalidad_academica_id
        WHERE c.eliminado_en IS NULL AND c.activo = TRUE
        GROUP BY c.id, c.codigo, c.nombre, f.nombre, ma.nombre
        ORDER BY c.nombre
    """), {"mid": malla_id}).mappings().all()

    niveles_rows = db.execute(text("""
        SELECT p.carrera_id, na.id, na.nombre,
               COUNT(DISTINCT p.asignatura_id) AS total_materias
        FROM sgetecba.pensum p
        JOIN sgetecba.niveles_academicos na ON na.id = p.nivel_academico_id
        WHERE p.malla_id = :mid
          AND p.eliminado_en IS NULL
          AND p.nivel_academico_id IS NOT NULL
        GROUP BY p.carrera_id, na.id, na.nombre
        ORDER BY p.carrera_id, na.id
    """), {"mid": malla_id}).mappings().all()

    niveles: dict[int, list[dict]] = {}
    for r in niveles_rows:
        niveles.setdefault(int(r["carrera_id"]), []).append({
            "id": r["id"],
            "nombre": r["nombre"],
            "total_materias": int(r["total_materias"] or 0),
        })

    return [
        {
            "id": r["id"],
            "codigo": r["codigo"],
            "nombre": r["nombre"],
            "facultad": r["facultad"],
            "modalidad": r["modalidad"],
            "total_materias": int(r["total_materias"] or 0),
            "niveles": niveles.get(int(r["id"]), []),
        }
        for r in rows
    ]


@router.get("/oferta-para-matricular")
def oferta_para_matricular(
    estudiante_id: int = Query(...),
    carrera_id: int | None = Query(default=None),
    turno_id: int | None = Query(default=None),
    grupo_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> list[dict]:
    if carrera_id is not None:
        carrera_clause = "AND oa.carrera_id = :carrera_id"
        params: dict = {"carrera_id": carrera_id}
    else:
        carrera_clause = "AND oa.carrera_id IS NULL"
        params = {}

    # Resolver anio_pensum: primero del registro estudiante_carreras, luego del período activo
    anio_pensum_row = None
    if carrera_id is not None:
        anio_pensum_row = db.execute(text("""
            SELECT ec.anio_pensum
            FROM sgetecba.estudiante_carreras ec
            WHERE ec.estudiante_id = :eid AND ec.carrera_id = :cid
              AND ec.eliminado_en IS NULL AND ec.activo = TRUE
            LIMIT 1
        """), {"eid": estudiante_id, "cid": carrera_id}).scalar_one_or_none()

    if anio_pensum_row is None:
        # Fallback: usar el anio_pensum del período activo más reciente
        anio_pensum_row = db.execute(text("""
            SELECT pa.anio_pensum
            FROM sgetecba.periodos_academicos pa
            WHERE pa.activo = TRUE AND pa.eliminado_en IS NULL AND pa.anio_pensum IS NOT NULL
            ORDER BY pa.id DESC LIMIT 1
        """)).scalar_one_or_none()

    pensum_anio_clause = "AND pen.anio = :anio_pensum" if anio_pensum_row else ""
    if anio_pensum_row:
        params["anio_pensum"] = anio_pensum_row

    turno_clause = "AND oa.turno_id = :turno_id" if turno_id is not None else ""
    if turno_id is not None:
        params["turno_id"] = turno_id
    grupo_clause = "AND oa.grupo_id = :grupo_id" if grupo_id is not None else ""
    if grupo_id is not None:
        params["grupo_id"] = grupo_id

    ofertas = db.execute(text(f"""
        SELECT
            oa.id,
            asig.id         AS asignatura_id,
            asig.nombre     AS asignatura_nombre,
            na.id           AS nivel_academico_id,
            na.nombre       AS nivel_nombre,
            t.id            AS turno_id,
            t.nombre        AS turno_nombre,
            g.id            AS grupo_id,
            g.nombre        AS grupo_nombre,
            pa.id           AS periodo_academico_id,
            pa.nombre       AS periodo_nombre,
            oa.activo,
            pen.codigo_en_carrera
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id AND asig.activo = TRUE
        JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id AND pa.activo = TRUE
        LEFT JOIN sgetecba.pensum pen
            ON pen.asignatura_id = asig.id
            AND pen.carrera_id = oa.carrera_id
            AND pen.eliminado_en IS NULL
            {pensum_anio_clause}
        LEFT JOIN sgetecba.niveles_academicos na
            ON na.id = COALESCE(oa.nivel_academico_id, pen.nivel_academico_id)
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
        WHERE oa.eliminado_en IS NULL AND oa.activo = TRUE
              {carrera_clause} {turno_clause} {grupo_clause}
        ORDER BY na.id NULLS LAST, asig.nombre
    """), params).mappings().all()

    oferta_ids = [r["id"] for r in ofertas]

    aprobadas: set[int] = set()
    activas_asig: set[int] = set()
    hist = db.execute(text("""
        SELECT DISTINCT oa2.asignatura_id, i.estado_inscripcion_id
        FROM sgetecba.inscripciones i
        JOIN sgetecba.ofertas_asignaturas oa2 ON oa2.id = i.oferta_asignatura_id
        WHERE i.estudiante_id = :eid AND i.eliminado_en IS NULL
    """), {"eid": estudiante_id}).mappings().all()
    for r in hist:
        if r["estado_inscripcion_id"] in (3, 7):
            aprobadas.add(r["asignatura_id"])
        elif r["estado_inscripcion_id"] == 1:
            activas_asig.add(r["asignatura_id"])

    horarios_map: dict[int, list[dict]] = {}
    if oferta_ids:
        hs = db.execute(text("""
            SELECT oferta_asignatura_id, dia_semana,
                   hora_inicio::text AS hora_inicio,
                   hora_fin::text    AS hora_fin
            FROM sgetecba.horario_clases
            WHERE oferta_asignatura_id = ANY(:ids)
              AND eliminado_en IS NULL AND activo = TRUE
        """), {"ids": oferta_ids}).mappings().all()
        for h in hs:
            oid = h["oferta_asignatura_id"]
            horarios_map.setdefault(oid, []).append({
                "dia_semana": h["dia_semana"],
                "hora_inicio": h["hora_inicio"],
                "hora_fin": h["hora_fin"],
            })

    result = []
    for o in ofertas:
        asig_id = o["asignatura_id"]
        result.append({
            "id": o["id"],
            "asignatura_id": asig_id,
            "asignatura_nombre": o["asignatura_nombre"],
            "nivel_academico_id": o["nivel_academico_id"],
            "nivel_nombre": o["nivel_nombre"],
            "nivel_texto": o["nivel_nombre"],
            "turno_id": o["turno_id"],
            "turno_nombre": o["turno_nombre"],
            "grupo_id": o["grupo_id"],
            "grupo_nombre": o["grupo_nombre"],
            "periodo_academico_id": o["periodo_academico_id"],
            "periodo_nombre": o["periodo_nombre"],
            "activo": bool(o["activo"]),
            "codigo_en_carrera": o.get("codigo_en_carrera"),
            "aprobada": asig_id in aprobadas,
            "ya_activa": asig_id in activas_asig,
            "horarios": horarios_map.get(o["id"], []),
        })

    return result


@router.post("/masiva", status_code=status.HTTP_201_CREATED)
def create_matriculacion_masiva(
    body: dict,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> dict:
    estudiante_id: int = body.get("estudiante_id")
    oferta_ids: list[int] = body.get("oferta_ids", [])
    estado_inscripcion_id: int | None = body.get("estado_inscripcion_id")
    fecha_inscripcion: str | None = body.get("fecha_inscripcion")
    observacion: str | None = body.get("observacion")

    if not estudiante_id or not oferta_ids:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="estudiante_id y oferta_ids son obligatorios.",
        )

    creadas = 0
    omitidas = 0
    errores: list[dict] = []

    for oferta_id in oferta_ids:
        existing = db.execute(
            text("""
                SELECT id FROM sgetecba.inscripciones
                WHERE estudiante_id = :est AND oferta_asignatura_id = :oa
                  AND eliminado_en IS NULL
            """),
            {"est": estudiante_id, "oa": oferta_id},
        ).fetchone()

        if existing:
            omitidas += 1
            continue

        try:
            new_id = db.execute(
                text("""
                    INSERT INTO sgetecba.inscripciones
                        (estudiante_id, oferta_asignatura_id, estado_inscripcion_id,
                         fecha_inscripcion, observacion, activo, creado_en, actualizado_en)
                    VALUES
                        (:estudiante_id, :oferta_asignatura_id, :estado_inscripcion_id,
                         :fecha_inscripcion, :observacion, TRUE, NOW(), NOW())
                    RETURNING id
                """),
                {
                    "estudiante_id": estudiante_id,
                    "oferta_asignatura_id": oferta_id,
                    "estado_inscripcion_id": estado_inscripcion_id,
                    "fecha_inscripcion": fecha_inscripcion,
                    "observacion": observacion,
                },
            ).scalar_one()
            creadas += 1
            emit_entity_event(
                entity="inscripcion",
                action="created",
                record_id=new_id,
                user_id=current_user["user_id"],
                module="matriculaciones",
                payload={"estudiante_id": estudiante_id, "oferta_asignatura_id": oferta_id},
                related_modules=["dashboard"],
                allowed_role_codes=ACADEMIC_ROLE_CODES,
            )
        except Exception as e:
            errores.append({"oferta_id": oferta_id, "error": str(e)})

    db.commit()

    return {
        "creadas": creadas,
        "omitidas": omitidas,
        "errores": errores,
    }

def _validar_cruces_horario(
    db: Session,
    periodo_academico_id: int,
    carrera_id: int,
    asignatura_ids: list[int],
    horario_ids: list[int] | None = None,
    turno_id: int | None = None,
    grupo_id: int | None = None,
) -> None:
    """Valida que los horarios seleccionados no tengan cruces de día/hora en horario_clases."""
    if not horario_ids or len(horario_ids) < 2:
        return

    filtros = [
        "h.id = ANY(:horario_ids)",
        "oa.periodo_academico_id = :periodo_id",
        "oa.carrera_id = :carrera_id",
        "oa.asignatura_id = ANY(:asignatura_ids)",
        "oa.eliminado_en IS NULL",
        "h.activo = TRUE",
    ]
    params: dict = {
        "horario_ids": horario_ids,
        "periodo_id": periodo_academico_id,
        "carrera_id": carrera_id,
        "asignatura_ids": asignatura_ids,
    }
    if turno_id is not None:
        filtros.append("oa.turno_id = :turno_id")
        params["turno_id"] = turno_id
    if grupo_id is not None:
        filtros.append("oa.grupo_id = :grupo_id")
        params["grupo_id"] = grupo_id

    where_sql = " AND ".join(filtros)
    rows = db.execute(
        text(f"""
            SELECT
                oa.asignatura_id,
                a.nombre AS asignatura_nombre,
                h.dia_semana,
                h.hora_inicio,
                h.hora_fin
            FROM sgetecba.horario_clases h
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = h.oferta_asignatura_id
            JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
            WHERE {where_sql}
            ORDER BY h.dia_semana, h.hora_inicio
        """),
        params,
    ).mappings().all()

    dias_map = {1: "Lunes", 2: "Martes", 3: "Miércoles", 4: "Jueves", 5: "Viernes", 6: "Sábado", 7: "Domingo"}
    for idx in range(len(rows)):
        r1 = rows[idx]
        if not r1.get("hora_inicio") or not r1.get("hora_fin"):
            continue
        for jdx in range(idx + 1, len(rows)):
            r2 = rows[jdx]
            if not r2.get("hora_inicio") or not r2.get("hora_fin"):
                continue
            if r1["asignatura_id"] == r2["asignatura_id"]:
                continue
            if r1["dia_semana"] == r2["dia_semana"]:
                if r1["hora_inicio"] < r2["hora_fin"] and r1["hora_fin"] > r2["hora_inicio"]:
                    dia_txt = dias_map.get(int(r1["dia_semana"] or 0), f"Día {r1['dia_semana']}")
                    hi1 = r1["hora_inicio"].strftime("%H:%M")
                    hf1 = r1["hora_fin"].strftime("%H:%M")
                    hi2 = r2["hora_inicio"].strftime("%H:%M")
                    hf2 = r2["hora_fin"].strftime("%H:%M")
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Cruce de horario detectado ({dia_txt}): "
                            f"{r1['asignatura_nombre']} ({hi1}-{hf1}) se solapa con "
                            f"{r2['asignatura_nombre']} ({hi2}-{hf2})."
                        ),
                    )


@router.post("/inscribir", status_code=status.HTTP_201_CREATED)
def inscribir_matricula(
    payload: MatriculacionInscribir,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> dict:
    """
    Registra la matrícula desde la malla de la carrera:
    - materias tomadas del pensum, no de las ofertas/horarios
    - cabecera en matriculaciones
    - inscripciones contra una oferta base del período (sin turno/grupo)
    - estudiante_carreras y estado INSCRITO
    """
    asignatura_ids = list(dict.fromkeys(payload.asignatura_ids))
    if not asignatura_ids:
        raise HTTPException(status_code=422, detail="Seleccioná al menos una materia.")

    estudiante = db.execute(
        text("""
            SELECT id, nombre_completo, cedula_identidad, codigo_estudiante,
                   plan_pago_id, carrera_id, turno_id, grupo_id, periodo_ingreso_id
            FROM sgetecba.estudiantes
            WHERE id = :id AND eliminado_en IS NULL
        """),
        {"id": payload.estudiante_id},
    ).mappings().first()
    if not estudiante:
        raise HTTPException(status_code=404, detail="Estudiante no encontrado.")

    carrera = db.execute(
        text("""
            SELECT id, codigo, nombre, modalidad_academica_id
            FROM sgetecba.carreras
            WHERE id = :id AND eliminado_en IS NULL AND activo = TRUE
        """),
        {"id": payload.carrera_id},
    ).mappings().first()
    if not carrera:
        raise HTTPException(status_code=404, detail="La carrera no existe o está inactiva.")

    periodo = db.execute(
        text("""
            SELECT id, codigo, nombre, fecha_inicio, fecha_fin
            FROM sgetecba.periodos_academicos
            WHERE id = :id AND eliminado_en IS NULL AND activo = TRUE
        """),
        {"id": payload.periodo_academico_id},
    ).mappings().first()
    if not periodo:
        raise HTTPException(status_code=404, detail="El período no existe o está inactivo.")

    _validar_cruces_horario(
        db=db,
        periodo_academico_id=payload.periodo_academico_id,
        carrera_id=payload.carrera_id,
        asignatura_ids=asignatura_ids,
        horario_ids=getattr(payload, "horario_ids", None),
        turno_id=getattr(payload, "turno_id", None),
        grupo_id=getattr(payload, "grupo_id", None),
    )

    malla_id = db.execute(
        text("""
            SELECT id FROM sgetecba.mallas_curriculares
            WHERE activo = TRUE ORDER BY id DESC LIMIT 1
        """)
    ).scalar()
    if not malla_id:
        raise HTTPException(status_code=400, detail="No hay una malla curricular activa.")

    nivel_clause = "AND p.nivel_academico_id = :nivel_id" if payload.nivel_academico_id is not None else ""
    params = {
        "carrera_id": payload.carrera_id,
        "malla_id": malla_id,
        "ids": asignatura_ids,
    }
    if payload.nivel_academico_id is not None:
        params["nivel_id"] = payload.nivel_academico_id

    materias = db.execute(
        text(f"""
            SELECT p.asignatura_id, p.nivel_academico_id, p.codigo_en_carrera,
                   a.codigo AS asignatura_codigo, a.nombre AS asignatura_nombre,
                   na.nombre AS nivel_nombre,
                   COALESCE(p.horas, a.horas_semanales, 0) AS horas
            FROM sgetecba.pensum p
            JOIN sgetecba.asignaturas a ON a.id = p.asignatura_id
            LEFT JOIN sgetecba.niveles_academicos na ON na.id = p.nivel_academico_id
            WHERE p.carrera_id = :carrera_id
              AND p.malla_id = :malla_id
              AND p.eliminado_en IS NULL
              AND p.asignatura_id = ANY(:ids)
              {nivel_clause}
            ORDER BY p.nivel_academico_id NULLS LAST, p.orden NULLS LAST, p.id
        """),
        params,
    ).mappings().all()
    if len(materias) != len(asignatura_ids):
        raise HTTPException(
            status_code=400,
            detail="Una o más materias no pertenecen a la malla o al nivel seleccionado.",
        )

    materias_por_id = {int(m["asignatura_id"]): m for m in materias}

    # Horarios elegidos por materia. Un estudiante puede elegir uno o varios bloques;
    # si una materia no tiene horario elegido, se mantiene la oferta base.
    selecciones_por_materia: dict[int, list[int]] = {}
    for seleccion in payload.selecciones:
        aid = int(seleccion.asignatura_id)
        if aid not in materias_por_id:
            raise HTTPException(
                status_code=400,
                detail="Una selección de horario no corresponde a las materias elegidas.",
            )
        horario_ids = [int(hid) for hid in seleccion.horario_ids]
        actuales = selecciones_por_materia.get(aid, [])
        selecciones_por_materia[aid] = list(dict.fromkeys([*actuales, *horario_ids]))

    existentes_rows = db.execute(
        text("""
            SELECT oa.asignatura_id, i.oferta_asignatura_id
            FROM sgetecba.inscripciones i
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
            WHERE i.estudiante_id = :estudiante_id
              AND i.eliminado_en IS NULL
              AND oa.periodo_academico_id = :periodo_id
        """),
        {
            "estudiante_id": payload.estudiante_id,
            "periodo_id": payload.periodo_academico_id,
        },
    ).mappings().all()
    existentes_pares = {
        (int(r["asignatura_id"]), int(r["oferta_asignatura_id"])) for r in existentes_rows
    }
    existentes_materias = {int(r["asignatura_id"]) for r in existentes_rows}

    horarios_por_id: dict[int, dict] = {}
    todos_horarios = sorted({hid for ids in selecciones_por_materia.values() for hid in ids})
    if todos_horarios:
        horarios_rows = db.execute(
            text("""
                SELECT
                    hc.id AS horario_id,
                    hc.oferta_asignatura_id,
                    hc.dia_semana,
                    hc.hora_inicio,
                    hc.hora_fin,
                    oa.asignatura_id,
                    oa.carrera_id,
                    oa.periodo_academico_id,
                    oa.nivel_academico_id,
                    oa.turno_id,
                    oa.grupo_id,
                    t.nombre AS turno_nombre,
                    g.nombre AS grupo_nombre
                FROM sgetecba.horario_clases hc
                JOIN sgetecba.ofertas_asignaturas oa ON oa.id = hc.oferta_asignatura_id
                LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
                LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
                WHERE hc.id = ANY(:ids)
                  AND hc.eliminado_en IS NULL AND hc.activo
                  AND oa.eliminado_en IS NULL
            """),
            {"ids": todos_horarios},
        ).mappings().all()
        horarios_por_id = {int(r["horario_id"]): dict(r) for r in horarios_rows}

        if len(horarios_por_id) != len(todos_horarios):
            raise HTTPException(
                status_code=400,
                detail="Uno o más horarios seleccionados no existen o fueron eliminados.",
            )

        for aid, horario_ids in selecciones_por_materia.items():
            materia = materias_por_id[aid]
            for hid in horario_ids:
                horario = horarios_por_id.get(hid)
                if not horario or int(horario["asignatura_id"]) != aid:
                    raise HTTPException(
                        status_code=400,
                        detail="Uno de los horarios no corresponde a la materia seleccionada.",
                    )
                if int(horario["carrera_id"] or 0) != payload.carrera_id:
                    raise HTTPException(
                        status_code=400,
                        detail="El horario no pertenece a la carrera seleccionada.",
                    )
                if int(horario["periodo_academico_id"] or 0) != payload.periodo_academico_id:
                    raise HTTPException(
                        status_code=400,
                        detail="El horario no pertenece al período seleccionado.",
                    )
                nivel_materia = materia.get("nivel_academico_id")
                if (
                    nivel_materia is not None
                    and horario.get("nivel_academico_id") is not None
                    and int(horario["nivel_academico_id"]) != int(nivel_materia)
                ):
                    raise HTTPException(
                        status_code=400,
                        detail="El horario no corresponde al nivel seleccionado.",
                    )

    nuevas_inscripciones: list[dict] = []
    omitidas = 0
    for materia in materias:
        aid = int(materia["asignatura_id"])
        horario_ids = selecciones_por_materia.get(aid, [])
        if horario_ids:
            ofertas = sorted({
                int(horarios_por_id[hid]["oferta_asignatura_id"]) for hid in horario_ids
            })
            for oferta_id in ofertas:
                if (aid, oferta_id) in existentes_pares:
                    omitidas += 1
                    continue
                nuevas_inscripciones.append({
                    "materia": materia,
                    "oferta_id": oferta_id,
                    "horario_ids": [
                        hid for hid in horario_ids
                        if int(horarios_por_id[hid]["oferta_asignatura_id"]) == oferta_id
                    ],
                })
        else:
            if aid in existentes_materias:
                omitidas += 1
                continue
            nuevas_inscripciones.append({
                "materia": materia,
                "oferta_id": None,
                "horario_ids": [],
            })

    if not nuevas_inscripciones:
        raise HTTPException(
            status_code=409,
            detail="El estudiante ya tiene inscritas todas las materias u horarios seleccionados en este período.",
        )

    fecha_matricula = payload.fecha_matricula or date.today()

    codigo_estudiante = estudiante.get("codigo_estudiante")
    if not codigo_estudiante:
        max_secuencia = db.execute(
            text("""
                SELECT COALESCE(MAX(substring(codigo_estudiante from '[0-9]{3}$')::int), 0)
                FROM sgetecba.estudiantes
                WHERE carrera_id = :carrera_id
                  AND codigo_estudiante ~ '^[A-Z]+-[0-9]{5}$'
                  AND eliminado_en IS NULL
            """),
            {"carrera_id": payload.carrera_id},
        ).scalar() or 0
        codigo_estudiante = (
            f"{carrera['codigo']}-{fecha_matricula.year % 100:02d}{max_secuencia + 1:03d}"
        )

    header = db.execute(
        text("""
            SELECT id, numero_matricula
            FROM sgetecba.matriculaciones
            WHERE estudiante_id = :estudiante_id
              AND carrera_id = :carrera_id
              AND periodo_academico_id = :periodo_id
              AND eliminado_en IS NULL
            LIMIT 1
        """),
        {
            "estudiante_id": payload.estudiante_id,
            "carrera_id": payload.carrera_id,
            "periodo_id": payload.periodo_academico_id,
        },
    ).mappings().first()

    if header:
        matriculacion_id = int(header["id"])
        numero_matricula = header.get("numero_matricula")
        if not numero_matricula:
            numero_matricula = f"MAT-{fecha_matricula.year}-{matriculacion_id:06d}"
            db.execute(
                text("UPDATE sgetecba.matriculaciones SET numero_matricula = :numero WHERE id = :id"),
                {"numero": numero_matricula, "id": matriculacion_id},
            )
    else:
        anteriores = db.execute(
            text("""
                SELECT COUNT(*) FROM sgetecba.inscripciones
                WHERE estudiante_id = :id AND eliminado_en IS NULL
            """),
            {"id": payload.estudiante_id},
        ).scalar() or 0
        tipo_inscripcion = "NUEVO" if anteriores == 0 else "REGULAR"

        estado_pago_id = db.execute(
            text("SELECT id FROM sgetecba.estados_pago WHERE codigo = 'PENDIENTE' LIMIT 1")
        ).scalar()

        matriculacion_id = db.execute(
            text("""
                INSERT INTO sgetecba.matriculaciones
                    (estudiante_id, carrera_id, periodo_academico_id, plan_pago_id,
                     estado_pago_id, turno_id, grupo_id, tipo_inscripcion,
                     fecha_matricula, observacion, activo)
                VALUES
                    (:estudiante_id, :carrera_id, :periodo_id, :plan_pago_id,
                     :estado_pago_id, NULL, NULL, :tipo_inscripcion,
                     :fecha_matricula, :observacion, TRUE)
                RETURNING id
            """),
            {
                "estudiante_id": payload.estudiante_id,
                "carrera_id": payload.carrera_id,
                "periodo_id": payload.periodo_academico_id,
                "plan_pago_id": estudiante.get("plan_pago_id"),
                "estado_pago_id": estado_pago_id,
                "tipo_inscripcion": tipo_inscripcion,
                "fecha_matricula": fecha_matricula,
                "observacion": payload.observacion,
            },
        ).scalar_one()
        numero_matricula = f"MAT-{fecha_matricula.year}-{matriculacion_id:06d}"
        db.execute(
            text("UPDATE sgetecba.matriculaciones SET numero_matricula = :numero WHERE id = :id"),
            {"numero": numero_matricula, "id": matriculacion_id},
        )

    # Carrera del estudiante (fuente oficial: estudiante_carreras)
    anio_pensum = db.execute(
        text("""
            SELECT MAX(anio) FROM sgetecba.pensum
            WHERE carrera_id = :carrera_id AND eliminado_en IS NULL
        """),
        {"carrera_id": payload.carrera_id},
    ).scalar()
    ec = db.execute(
        text("""
            SELECT id FROM sgetecba.estudiante_carreras
            WHERE estudiante_id = :estudiante_id
              AND carrera_id = :carrera_id
              AND eliminado_en IS NULL
            LIMIT 1
        """),
        {"estudiante_id": payload.estudiante_id, "carrera_id": payload.carrera_id},
    ).scalar()
    if ec:
        db.execute(
            text("""
                UPDATE sgetecba.estudiante_carreras
                SET periodo_ingreso_id = COALESCE(periodo_ingreso_id, :periodo_id),
                    anio_pensum = COALESCE(anio_pensum, :anio_pensum),
                    activo = TRUE,
                    actualizado_en = now()
                WHERE id = :id
            """),
            {
                "id": ec,
                "periodo_id": payload.periodo_academico_id,
                "anio_pensum": anio_pensum,
            },
        )
    else:
        db.execute(
            text("""
                INSERT INTO sgetecba.estudiante_carreras
                    (estudiante_id, carrera_id, periodo_ingreso_id, anio_pensum, activo)
                VALUES
                    (:estudiante_id, :carrera_id, :periodo_id, :anio_pensum, TRUE)
            """),
            {
                "estudiante_id": payload.estudiante_id,
                "carrera_id": payload.carrera_id,
                "periodo_id": payload.periodo_academico_id,
                "anio_pensum": anio_pensum,
            },
        )

    estado_activa = db.execute(
        text("SELECT id FROM sgetecba.estados_inscripcion WHERE codigo = 'ACTIVA' LIMIT 1")
    ).scalar()

    # Determinar turno y grupo prioritario (de payload, o materias con oferta seleccionada, o estudiante)
    ofertas_con_turno = [item["oferta_id"] for item in nuevas_inscripciones if item.get("oferta_id")]
    turno_sugerido = payload.turno_id
    grupo_sugerido = payload.grupo_id
    if not turno_sugerido and ofertas_con_turno:
        tg = db.execute(
            text("""
                SELECT turno_id, grupo_id, COUNT(*) as c
                FROM sgetecba.ofertas_asignaturas
                WHERE id = ANY(:ids) AND turno_id IS NOT NULL
                GROUP BY turno_id, grupo_id
                ORDER BY c DESC LIMIT 1
            """),
            {"ids": ofertas_con_turno},
        ).mappings().first()
        if tg:
            turno_sugerido = tg["turno_id"]
            if not grupo_sugerido:
                grupo_sugerido = tg["grupo_id"]
    if not turno_sugerido and estudiante.get("turno_id"):
        turno_sugerido = estudiante["turno_id"]
        if not grupo_sugerido:
            grupo_sugerido = estudiante.get("grupo_id")

    # Actualizar turno_id y grupo_id en la matriculación y en el estudiante
    if turno_sugerido:
        db.execute(
            text("""
                UPDATE sgetecba.matriculaciones
                SET turno_id = COALESCE(turno_id, :turno_id),
                    grupo_id = COALESCE(grupo_id, :grupo_id)
                WHERE id = :mid
            """),
            {"turno_id": turno_sugerido, "grupo_id": grupo_sugerido, "mid": matriculacion_id},
        )
        db.execute(
            text("""
                UPDATE sgetecba.estudiantes
                SET turno_id = COALESCE(turno_id, :turno_id),
                    grupo_id = COALESCE(grupo_id, :grupo_id)
                WHERE id = :eid
            """),
            {"turno_id": turno_sugerido, "grupo_id": grupo_sugerido, "eid": payload.estudiante_id},
        )

    for item in nuevas_inscripciones:
        materia = item["materia"]
        asignatura_id = int(materia["asignatura_id"])
        nivel_id = materia.get("nivel_academico_id")
        oferta_id = item["oferta_id"]

        if not oferta_id:
            # 1. Intentar vincular con la oferta planificada del mismo turno/grupo sugerido (con o sin docente)
            if turno_sugerido:
                oferta_id = db.execute(
                    text("""
                        SELECT id FROM sgetecba.ofertas_asignaturas
                        WHERE asignatura_id = :asignatura_id
                          AND carrera_id = :carrera_id
                          AND periodo_academico_id = :periodo_id
                          AND turno_id = :turno_id
                          AND eliminado_en IS NULL
                          AND activo = TRUE
                        ORDER BY (CASE WHEN CAST(:grupo_id AS INTEGER) IS NOT NULL
                                       AND grupo_id = CAST(:grupo_id AS INTEGER)
                                      THEN 0 ELSE 1 END), id
                        LIMIT 1
                    """),
                    {
                        "asignatura_id": asignatura_id,
                        "carrera_id": payload.carrera_id,
                        "periodo_id": payload.periodo_academico_id,
                        "turno_id": turno_sugerido,
                        "grupo_id": grupo_sugerido,
                    },
                ).scalar()

            # 2. Si no hay con ese turno, buscar cualquier oferta planificada activa con horario para esta materia
            if not oferta_id:
                oferta_id = db.execute(
                    text("""
                        SELECT oa.id FROM sgetecba.ofertas_asignaturas oa
                        JOIN sgetecba.horario_clases hc ON hc.oferta_asignatura_id = oa.id AND hc.eliminado_en IS NULL AND hc.activo = TRUE
                        WHERE oa.asignatura_id = :asignatura_id
                          AND oa.carrera_id = :carrera_id
                          AND oa.periodo_academico_id = :periodo_id
                          AND oa.eliminado_en IS NULL
                          AND oa.activo = TRUE
                        ORDER BY (CASE WHEN CAST(:turno_id AS INTEGER) IS NOT NULL
                                       AND oa.turno_id = CAST(:turno_id AS INTEGER)
                                      THEN 0 ELSE 1 END),
                                 oa.turno_id NULLS LAST, oa.id
                        LIMIT 1
                    """),
                    {
                        "asignatura_id": asignatura_id,
                        "carrera_id": payload.carrera_id,
                        "periodo_id": payload.periodo_academico_id,
                        "turno_id": turno_sugerido,
                    },
                ).scalar()

            # 3. Fallback a la oferta base sin turno
            if not oferta_id:
                oferta_id = db.execute(
                    text("""
                        SELECT id FROM sgetecba.ofertas_asignaturas
                        WHERE asignatura_id = :asignatura_id
                          AND carrera_id = :carrera_id
                          AND periodo_academico_id = :periodo_id
                          AND nivel_academico_id IS NOT DISTINCT FROM :nivel_id
                          AND turno_id IS NULL
                          AND grupo_id IS NULL
                          AND eliminado_en IS NULL
                        LIMIT 1
                    """),
                    {
                        "asignatura_id": asignatura_id,
                        "carrera_id": payload.carrera_id,
                        "periodo_id": payload.periodo_academico_id,
                        "nivel_id": nivel_id,
                    },
                ).scalar()

            # 4. Crear oferta base si no existe
            if not oferta_id:
                oferta_id = db.execute(
                    text("""
                        INSERT INTO sgetecba.ofertas_asignaturas
                            (asignatura_id, carrera_id, modalidad_academica_id,
                             periodo_academico_id, nivel_academico_id, turno_id, grupo_id,
                             activo, tipo_oferta, cupo_maximo)
                        VALUES
                            (:asignatura_id, :carrera_id, :modalidad_id,
                             :periodo_id, :nivel_id, NULL, NULL,
                             TRUE, 'BASE', 999)
                        RETURNING id
                    """),
                    {
                        "asignatura_id": asignatura_id,
                        "carrera_id": payload.carrera_id,
                        "modalidad_id": carrera.get("modalidad_academica_id"),
                        "periodo_id": payload.periodo_academico_id,
                        "nivel_id": nivel_id,
                    },
                ).scalar_one()

        db.execute(
            text("""
                INSERT INTO sgetecba.inscripciones
                    (estudiante_id, oferta_asignatura_id, estado_inscripcion_id,
                     fecha_inscripcion, matriculacion_id, activo)
                VALUES
                    (:estudiante_id, :oferta_id, :estado_id,
                     :fecha_inscripcion, :matriculacion_id, TRUE)
            """),
            {
                "estudiante_id": payload.estudiante_id,
                "oferta_id": oferta_id,
                "estado_id": estado_activa,
                "fecha_inscripcion": fecha_matricula,
                "matriculacion_id": matriculacion_id,
            },
        )

    # Turno y grupo mayoritarios de la matrícula: se cuentan las inscripciones
    # por turno/grupo y gana el que tenga más materias.
    turno_mayoria = db.execute(
        text("""
            SELECT oa.turno_id, COUNT(DISTINCT oa.asignatura_id) AS total
            FROM sgetecba.inscripciones i
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
            WHERE i.matriculacion_id = :mid
              AND i.eliminado_en IS NULL
              AND oa.turno_id IS NOT NULL
            GROUP BY oa.turno_id
            ORDER BY total DESC, oa.turno_id
            LIMIT 1
        """),
        {"mid": matriculacion_id},
    ).first()
    grupo_mayoria = db.execute(
        text("""
            SELECT oa.grupo_id, COUNT(DISTINCT oa.asignatura_id) AS total
            FROM sgetecba.inscripciones i
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
            WHERE i.matriculacion_id = :mid
              AND i.eliminado_en IS NULL
              AND oa.grupo_id IS NOT NULL
            GROUP BY oa.grupo_id
            ORDER BY total DESC, oa.grupo_id
            LIMIT 1
        """),
        {"mid": matriculacion_id},
    ).first()
    if turno_mayoria or grupo_mayoria:
        db.execute(
            text("""
                UPDATE sgetecba.matriculaciones
                SET turno_id = COALESCE(:turno_id, turno_id),
                    grupo_id = COALESCE(:grupo_id, grupo_id)
                WHERE id = :id
            """),
            {
                "turno_id": turno_mayoria[0] if turno_mayoria else None,
                "grupo_id": grupo_mayoria[0] if grupo_mayoria else None,
                "id": matriculacion_id,
            },
        )

    estado_inscrito = db.execute(
        text("SELECT id FROM sgetecba.estados_estudiante WHERE codigo = 'INSCRITO' LIMIT 1")
    ).scalar()
    if not estado_inscrito:
        estado_inscrito = db.execute(
            text("SELECT id FROM sgetecba.estados_estudiante WHERE codigo = 'ACTIVO' LIMIT 1")
        ).scalar()

    db.execute(
        text("""
            UPDATE sgetecba.estudiantes
            SET estado_estudiante_id = COALESCE(:estado_id, estado_estudiante_id),
                activo = TRUE,
                carrera_id = :carrera_id,
                codigo_estudiante = COALESCE(:codigo_estudiante, codigo_estudiante),
                periodo_ingreso_id = COALESCE(periodo_ingreso_id, :periodo_id),
                actualizado_en = now()
            WHERE id = :estudiante_id AND eliminado_en IS NULL
        """),
        {
            "estado_id": estado_inscrito,
            "carrera_id": payload.carrera_id,
            "codigo_estudiante": codigo_estudiante,
            "periodo_id": payload.periodo_academico_id,
            "estudiante_id": payload.estudiante_id,
        },
    )

    materias_respuesta = []
    materias_vistas: set[int] = set()
    for item in nuevas_inscripciones:
        m = item["materia"]
        aid = int(m["asignatura_id"])
        if aid in materias_vistas:
            continue
        materias_vistas.add(aid)
        materias_respuesta.append({
            "asignatura_id": aid,
            "codigo": m["asignatura_codigo"],
            "nombre": m["asignatura_nombre"],
            "nivel": m.get("nivel_nombre"),
            "horas": int(m.get("horas") or 0),
        })

    db.commit()

    emit_entity_event(
        entity="matricula",
        action="created",
        record_id=matriculacion_id,
        user_id=current_user["user_id"],
        module="matriculaciones",
        payload={
            "estudiante_id": payload.estudiante_id,
            "carrera_id": payload.carrera_id,
            "periodo_academico_id": payload.periodo_academico_id,
            "materias": len(materias_respuesta),
        },
        related_modules=["dashboard", "estudiantes"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )

    return {
        "ok": True,
        "matriculacion_id": matriculacion_id,
        "numero_matricula": numero_matricula,
        "creadas": len(materias_respuesta),
        "inscripciones_creadas": len(nuevas_inscripciones),
        "omitidas": omitidas,
        "estudiante": {
            "id": estudiante["id"],
            "nombre_completo": estudiante["nombre_completo"],
            "cedula_identidad": estudiante.get("cedula_identidad"),
            "codigo_estudiante": codigo_estudiante,
        },
        "carrera": {"id": carrera["id"], "nombre": carrera["nombre"], "codigo": carrera["codigo"]},
        "periodo": {"id": periodo["id"], "nombre": periodo["nombre"]},
        "materias": materias_respuesta,
    }


@router.get("/panel-alumnos")
def panel_alumnos(
    periodo_academico_id: int = Query(...),
    carrera_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> dict:
    carrera_filter_oa = "AND oa.carrera_id = :carrera_id" if carrera_id is not None else ""
    carrera_filter_oa2 = "AND oa2.carrera_id = :carrera_id" if carrera_id is not None else ""
    carrera_filter_ec = "AND ec.carrera_id = :carrera_id" if carrera_id is not None else ""
    params: dict = {"periodo_id": periodo_academico_id}
    if carrera_id is not None:
        params["carrera_id"] = carrera_id

    con_rows = db.execute(text(f"""
        SELECT
            e.id                                AS estudiante_id,
            e.nombre_completo,
            e.cedula_identidad,
            COUNT(DISTINCT i.id)                AS materias_count,
            STRING_AGG(DISTINCT asig.nombre, ', ') AS materias_texto,
            MIN(ec.anio_pensum)                 AS anio_pensum,
            NOT EXISTS (
                SELECT 1
                FROM sgetecba.inscripciones i2
                JOIN sgetecba.ofertas_asignaturas oa2 ON oa2.id = i2.oferta_asignatura_id
                WHERE i2.estudiante_id = e.id
                  AND i2.eliminado_en IS NULL
                  AND oa2.periodo_academico_id != :periodo_id
                  {carrera_filter_oa2}
            ) AS es_nuevo
        FROM sgetecba.inscripciones i
        JOIN sgetecba.estudiantes e ON e.id = i.estudiante_id AND e.eliminado_en IS NULL
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
        JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
        LEFT JOIN sgetecba.estudiante_carreras ec
            ON ec.estudiante_id = e.id AND ec.eliminado_en IS NULL AND ec.activo = TRUE
            {carrera_filter_ec}
        WHERE i.eliminado_en IS NULL
          AND oa.periodo_academico_id = :periodo_id
          AND i.estado_inscripcion_id = 1
          {carrera_filter_oa}
        GROUP BY e.id, e.nombre_completo, e.cedula_identidad
        ORDER BY e.nombre_completo
    """), params).mappings().all()

    sin_rows = db.execute(text(f"""
        SELECT
            e.id            AS estudiante_id,
            e.nombre_completo,
            e.cedula_identidad
        FROM sgetecba.estudiantes e
        WHERE e.eliminado_en IS NULL
          AND e.activo = TRUE
          AND NOT EXISTS (
              SELECT 1
              FROM sgetecba.inscripciones i
              JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
              WHERE i.estudiante_id = e.id
                AND i.eliminado_en IS NULL
                AND oa.periodo_academico_id = :periodo_id
                AND i.estado_inscripcion_id = 1
                {carrera_filter_oa}
          )
          AND EXISTS (
              SELECT 1
              FROM sgetecba.inscripciones i2
              JOIN sgetecba.ofertas_asignaturas oa2 ON oa2.id = i2.oferta_asignatura_id
              WHERE i2.estudiante_id = e.id
                AND i2.eliminado_en IS NULL
                {carrera_filter_oa2}
          )
        ORDER BY e.nombre_completo
    """), params).mappings().all()

    return {
        "con_materias": [
            {
                "estudiante_id": r["estudiante_id"],
                "nombre_completo": r["nombre_completo"],
                "cedula_identidad": r["cedula_identidad"],
                "materias_count": r["materias_count"],
                "materias": [m.strip() for m in (r["materias_texto"] or "").split(",") if m.strip()],
                "anio_pensum": r["anio_pensum"],
                "es_nuevo": bool(r["es_nuevo"]),
            }
            for r in con_rows
        ],
        "sin_materias": [
            {
                "estudiante_id": r["estudiante_id"],
                "nombre_completo": r["nombre_completo"],
                "cedula_identidad": r["cedula_identidad"],
                "materias_count": 0,
                "materias": [],
                "es_nuevo": False,
            }
            for r in sin_rows
        ],
    }


@router.get("/resumen-horarios")
def resumen_horarios_por_carrera(
    periodo_id: int = Query(...),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles("ADMIN", "ASISTENTE_ACADEMICO", "SECRETARIA")),
) -> dict:
    """Devuelve cuántas materias distintas tienen horario asignado por carrera en un período."""
    rows = db.execute(
        text("""
            SELECT oa.carrera_id, COUNT(DISTINCT oa.asignatura_id) AS materias_con_horario
            FROM sgetecba.ofertas_asignaturas oa
            JOIN sgetecba.horario_clases hc ON hc.oferta_asignatura_id = oa.id AND hc.eliminado_en IS NULL
            WHERE oa.periodo_academico_id = :pid
              AND oa.eliminado_en IS NULL
            GROUP BY oa.carrera_id
        """),
        {"pid": periodo_id},
    ).mappings().all()
    return {str(r["carrera_id"]): int(r["materias_con_horario"] or 0) for r in rows}


@router.delete("/limpiar-todas", status_code=200)
def limpiar_todas_matriculaciones(
    confirmar: bool = Query(default=False, description="Debe enviarse confirmar=true para ejecutar la limpieza"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles("ADMIN")),
) -> dict:
    """
    Elimina PERMANENTEMENTE todas las matrículas e inscripciones históricas de la base de datos.
    Solo accesible para el rol ADMIN. Requiere el query param confirmar=true.

    Debe declararse antes de ``/{matriculacion_id}``: si no, FastAPI intenta parsear
    "limpiar-todas" como entero y responde 422 con un ``detail`` en formato lista.
    """
    if not confirmar:
        raise HTTPException(
            status_code=400,
            detail="Debes enviar confirmar=true para ejecutar esta operación destructiva.",
        )

    # Contar antes de borrar para el reporte
    totales = db.execute(text("""
        SELECT
            (SELECT COUNT(*) FROM sgetecba.inscripciones) AS total_inscripciones,
            (SELECT COUNT(*) FROM sgetecba.matriculaciones) AS total_matriculaciones,
            (SELECT COUNT(*) FROM sgetecba.detalle_asistencia) AS total_detalle_asistencia,
            (SELECT COUNT(*) FROM sgetecba.estudiante_carreras) AS total_estudiante_carreras,
            (SELECT COUNT(*) FROM sgetecba.notas_finales) AS total_notas_finales,
            (SELECT COUNT(*) FROM sgetecba.sesiones_asistencia) AS total_sesiones_asistencia
    """)).mappings().first()

    # Borrar en orden de dependencias (hijos primero).
    # Se limpian todos los datos operativos (matrículas, notas, asistencias, caja,
    # deudas históricas, becas, licencias, abandonos, plazos y logs), conservando
    # fichas de estudiantes, usuarios, roles, docentes, períodos, horarios, ofertas,
    # malla curricular, catálogos y tarifarios.
    db.execute(text("DELETE FROM sgetecba.descuentos_plan"))
    db.execute(text("DELETE FROM sgetecba.beca_aplicaciones"))
    db.execute(text("DELETE FROM sgetecba.pagos_estudiante"))
    db.execute(text("DELETE FROM sgetecba.plan_pago_items"))
    db.execute(text("DELETE FROM sgetecba.planes_pago_estudiante"))
    db.execute(text("DELETE FROM sgetecba.becas_estudiante"))
    db.execute(text("DELETE FROM sgetecba.cierres_gestion_caja"))
    db.execute(text("DELETE FROM sgetecba.turnos_caja"))
    if db.execute(text("SELECT to_regclass('sgetecba.deudas_historicas')")).scalar():
        db.execute(text("DELETE FROM sgetecba.deudas_historicas"))
    if db.execute(text("SELECT to_regclass('sgetecba.desglose_notas')")).scalar():
        db.execute(text("DELETE FROM sgetecba.desglose_notas"))
    db.execute(text("DELETE FROM sgetecba.calificaciones"))
    db.execute(text("DELETE FROM sgetecba.notas_finales"))
    db.execute(text("DELETE FROM sgetecba.faltas"))
    db.execute(text("DELETE FROM sgetecba.detalle_asistencia"))
    db.execute(text("DELETE FROM sgetecba.sesiones_asistencia"))
    db.execute(text("DELETE FROM sgetecba.abandonos_estudiantes"))
    db.execute(text("DELETE FROM sgetecba.licencias_estudiante"))
    db.execute(text("DELETE FROM sgetecba.licencias_estudiantes"))
    db.execute(text("DELETE FROM sgetecba.historial_estados_estudiante"))
    if db.execute(text("SELECT to_regclass('sgetecba.plazos_entrega_docente')")).scalar():
        db.execute(text("DELETE FROM sgetecba.plazos_entrega_docente"))
    db.execute(text("DELETE FROM sgetecba.inscripciones"))
    db.execute(text("DELETE FROM sgetecba.matriculaciones"))

    # Limpiar historial de carreras/facultades asignadas y lotes de staging
    db.execute(text("DELETE FROM sgetecba.estudiante_carreras"))
    db.execute(text("DELETE FROM sgetecba.estudiante_facultades"))
    db.execute(text("DELETE FROM sgetecba.errores_importacion"))
    db.execute(text("DELETE FROM sgetecba.conflictos_datos"))
    db.execute(text("DELETE FROM sgetecba.archivos_importacion"))
    db.execute(text("DELETE FROM sgetecba.staging_estudiantes_unificados"))
    db.execute(text("DELETE FROM sgetecba.lotes_importacion"))
    db.execute(text("DELETE FROM sgetecba.mapa_fuentes_estudiante"))
    db.execute(text("DELETE FROM sgetecba.auditoria_logs"))
    estudiantes_actualizados = db.execute(text("""
        UPDATE sgetecba.estudiantes
        SET carrera_id = NULL,
            periodo_ingreso_id = NULL,
            turno_id = NULL,
            grupo_id = NULL,
            plan_pago_id = NULL,
            anio_pensum = NULL,
            fecha_inscripcion = NULL,
            estado_estudiante_id = CASE
                WHEN estado_estudiante_id IN (
                    SELECT id FROM sgetecba.estados_estudiante
                    WHERE codigo IN ('INSCRITO', 'PREINSCRITO', 'LICENCIA', 'CONGELADO')
                ) THEN (
                    SELECT id FROM sgetecba.estados_estudiante WHERE codigo = 'INTERESADO' LIMIT 1
                )
                ELSE estado_estudiante_id
            END,
            actualizado_en = now()
        WHERE eliminado_en IS NULL
          AND (
              carrera_id IS NOT NULL
              OR periodo_ingreso_id IS NOT NULL
              OR turno_id IS NOT NULL
              OR grupo_id IS NOT NULL
              OR plan_pago_id IS NOT NULL
              OR anio_pensum IS NOT NULL
              OR fecha_inscripcion IS NOT NULL
              OR estado_estudiante_id IN (
                  SELECT id FROM sgetecba.estados_estudiante
                  WHERE codigo IN ('INSCRITO', 'PREINSCRITO', 'LICENCIA', 'CONGELADO')
              )
          )
    """)).rowcount or 0

    db.commit()

    return {
        "mensaje": (
            "Base operativa limpiada correctamente (matrículas, notas, asistencias, caja, "
            "deudas históricas, becas, licencias y logs). Se conservaron estudiantes, usuarios, "
            "roles, docentes, horarios, malla, catálogos y tarifarios."
        ),
        "eliminados": {
            "inscripciones": int(totales["total_inscripciones"] or 0),
            "matriculaciones": int(totales["total_matriculaciones"] or 0),
            "detalle_asistencia": int(totales["total_detalle_asistencia"] or 0),
            "sesiones_asistencia": int(totales["total_sesiones_asistencia"] or 0),
            "notas_finales": int(totales["total_notas_finales"] or 0),
            "estudiante_carreras": int(totales["total_estudiante_carreras"] or 0),
        },
        "estudiantes_actualizados": int(estudiantes_actualizados),
    }


@router.get("/{matriculacion_id}", response_model=MatriculacionRead)
def get_matriculacion(
    matriculacion_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> MatriculacionRead:
    row = db.execute(
        text(f"{_SELECT_MATRICULA_CABECERA} AND m.id = :id GROUP BY m.id, e.id, c.id, pa.id, ep.nombre LIMIT 1"),
        {"id": matriculacion_id},
    ).mappings().first()
    if not row:
        row = db.execute(
            text(f"{_SELECT_MATRICULACION} AND i.id = :id LIMIT 1"),
            {"id": matriculacion_id},
        ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Matriculación no encontrada.")
    return _row_to_read(dict(row))


@router.post("", response_model=MatriculacionRead, status_code=status.HTTP_201_CREATED)
def create_matriculacion(
    body: MatriculacionCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> MatriculacionRead:
    existing = db.execute(
        text("""
            SELECT id FROM sgetecba.inscripciones
            WHERE estudiante_id = :est AND oferta_asignatura_id = :oa
              AND eliminado_en IS NULL
        """),
        {"est": body.estudiante_id, "oa": body.oferta_asignatura_id},
    ).fetchone()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El estudiante ya está inscrito en esa oferta.",
        )

    new_id = db.execute(
        text("""
            INSERT INTO sgetecba.inscripciones
                (estudiante_id, oferta_asignatura_id, estado_inscripcion_id,
                 fecha_inscripcion, codigo_estudiante_origen, cedula_identidad_origen,
                 observacion, activo, creado_en, actualizado_en)
            VALUES
                (:estudiante_id, :oferta_asignatura_id, :estado_inscripcion_id,
                 :fecha_inscripcion, :codigo_estudiante_origen, :cedula_identidad_origen,
                 :observacion, TRUE, NOW(), NOW())
            RETURNING id
        """),
        {
            "estudiante_id": body.estudiante_id,
            "oferta_asignatura_id": body.oferta_asignatura_id,
            "estado_inscripcion_id": body.estado_inscripcion_id,
            "fecha_inscripcion": body.fecha_inscripcion,
            "codigo_estudiante_origen": body.codigo_estudiante_origen,
            "cedula_identidad_origen": body.cedula_identidad_origen,
            "observacion": body.observacion,
        },
    ).scalar_one()
    db.commit()

    emit_entity_event(
        entity="inscripcion",
        action="created",
        record_id=new_id,
        user_id=current_user["user_id"],
        module="matriculaciones",
        payload={"estudiante_id": body.estudiante_id, "oferta_asignatura_id": body.oferta_asignatura_id},
        related_modules=["dashboard"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )

    row = db.execute(
        text(f"{_SELECT_MATRICULACION} AND i.id = :id LIMIT 1"),
        {"id": new_id},
    ).mappings().first()
    return _row_to_read(dict(row))


@router.put("/{matriculacion_id}", response_model=MatriculacionRead)
def update_matriculacion(
    matriculacion_id: int,
    body: MatriculacionUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> MatriculacionRead:
    existing = db.execute(
        text("SELECT id FROM sgetecba.inscripciones WHERE id = :id AND eliminado_en IS NULL"),
        {"id": matriculacion_id},
    ).fetchone()
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Matriculación no encontrada.")

    fields: dict = {}
    if body.estado_inscripcion_id is not None:
        fields["estado_inscripcion_id"] = body.estado_inscripcion_id
    if body.fecha_inscripcion is not None:
        fields["fecha_inscripcion"] = body.fecha_inscripcion
    if body.codigo_estudiante_origen is not None:
        fields["codigo_estudiante_origen"] = body.codigo_estudiante_origen
    if body.cedula_identidad_origen is not None:
        fields["cedula_identidad_origen"] = body.cedula_identidad_origen
    if body.observacion is not None:
        fields["observacion"] = body.observacion
    if body.activo is not None:
        fields["activo"] = body.activo

    if fields:
        set_clause = ", ".join(f"{k} = :{k}" for k in fields)
        fields["id"] = matriculacion_id
        db.execute(
            text(f"UPDATE sgetecba.inscripciones SET {set_clause}, actualizado_en = NOW() WHERE id = :id"),
            fields,
        )
        db.commit()

    emit_entity_event(
        entity="inscripcion",
        action="updated",
        record_id=matriculacion_id,
        user_id=current_user["user_id"],
        module="matriculaciones",
        payload={"fields": sorted(k for k in fields.keys() if k != "id")},
        related_modules=["dashboard"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )

    row = db.execute(
        text(f"{_SELECT_MATRICULACION} AND i.id = :id LIMIT 1"),
        {"id": matriculacion_id},
    ).mappings().first()
    return _row_to_read(dict(row))


def _sync_estudiante_tras_eliminar_matriculacion(
    db: Session,
    estudiante_id: int,
    carrera_id_eliminada: int | None = None,
) -> None:
    """Sincroniza estudiante_carreras y el estado del estudiante tras eliminar matrícula(s)."""
    if carrera_id_eliminada is not None:
        tiene_otra_en_carrera = db.execute(
            text("""
                SELECT 1
                FROM sgetecba.matriculaciones
                WHERE estudiante_id = :eid
                  AND carrera_id = :cid
                  AND eliminado_en IS NULL
                  AND activo = TRUE
                LIMIT 1
            """),
            {"eid": estudiante_id, "cid": carrera_id_eliminada},
        ).scalar()
        if not tiene_otra_en_carrera:
            db.execute(
                text("""
                    UPDATE sgetecba.estudiante_carreras
                    SET eliminado_en = COALESCE(eliminado_en, NOW()),
                        activo = FALSE,
                        actualizado_en = NOW()
                    WHERE estudiante_id = :eid
                      AND carrera_id = :cid
                      AND eliminado_en IS NULL
                """),
                {"eid": estudiante_id, "cid": carrera_id_eliminada},
            )

    otra_mat = db.execute(
        text("""
            SELECT id, carrera_id, turno_id, grupo_id
            FROM sgetecba.matriculaciones
            WHERE estudiante_id = :eid
              AND eliminado_en IS NULL
              AND activo = TRUE
            ORDER BY id DESC
            LIMIT 1
        """),
        {"eid": estudiante_id},
    ).mappings().first()

    tiene_insc_activas = db.execute(
        text("""
            SELECT 1
            FROM sgetecba.inscripciones
            WHERE estudiante_id = :eid
              AND eliminado_en IS NULL
              AND activo = TRUE
              AND fecha_baja IS NULL
            LIMIT 1
        """),
        {"eid": estudiante_id},
    ).scalar()

    if otra_mat:
        db.execute(
            text("""
                UPDATE sgetecba.estudiantes
                SET carrera_id = :cid,
                    turno_id = COALESCE(:tid, turno_id),
                    grupo_id = COALESCE(:gid, grupo_id),
                    actualizado_en = NOW()
                WHERE id = :eid AND eliminado_en IS NULL
            """),
            {
                "eid": estudiante_id,
                "cid": otra_mat["carrera_id"],
                "tid": otra_mat["turno_id"],
                "gid": otra_mat["grupo_id"],
            },
        )
    elif not tiene_insc_activas:
        pendiente_id = db.execute(
            text("""
                SELECT id FROM sgetecba.estados_estudiante
                WHERE codigo = 'PENDIENTE_MATRICULA'
                LIMIT 1
            """)
        ).scalar()
        if not pendiente_id:
            pendiente_id = db.execute(
                text("SELECT id FROM sgetecba.estados_estudiante WHERE codigo = 'INTERESADO' LIMIT 1")
            ).scalar()
        db.execute(
            text("""
                UPDATE sgetecba.estudiantes
                SET carrera_id = NULL,
                    periodo_ingreso_id = NULL,
                    turno_id = NULL,
                    grupo_id = NULL,
                    plan_pago_id = NULL,
                    anio_pensum = NULL,
                    fecha_inscripcion = NULL,
                    estado_estudiante_id = CASE
                        WHEN estado_estudiante_id IN (
                            SELECT id FROM sgetecba.estados_estudiante
                            WHERE codigo IN ('INSCRITO', 'ACTIVO', 'PREINSCRITO')
                        ) THEN COALESCE(:pendiente_id, estado_estudiante_id)
                        ELSE estado_estudiante_id
                    END,
                    actualizado_en = NOW()
                WHERE id = :eid AND eliminado_en IS NULL
            """),
            {"eid": estudiante_id, "pendiente_id": pendiente_id},
        )


@router.delete("/{matriculacion_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_matriculacion(
    matriculacion_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> None:
    # 1. Probar si es cabecera de matriculación
    mat = db.execute(
        text("""
            SELECT id, estudiante_id, carrera_id
            FROM sgetecba.matriculaciones
            WHERE id = :id AND eliminado_en IS NULL
        """),
        {"id": matriculacion_id},
    ).mappings().first()

    if mat:
        db.execute(
            text("""
                UPDATE sgetecba.inscripciones
                SET eliminado_en = NOW(),
                    activo = FALSE,
                    fecha_baja = COALESCE(fecha_baja, CURRENT_DATE),
                    actualizado_en = NOW()
                WHERE matriculacion_id = :id AND eliminado_en IS NULL
            """),
            {"id": matriculacion_id},
        )
        db.execute(
            text("UPDATE sgetecba.matriculaciones SET eliminado_en = NOW(), activo = false, actualizado_en = NOW() WHERE id = :id"),
            {"id": matriculacion_id},
        )
        _sync_estudiante_tras_eliminar_matriculacion(
            db,
            int(mat["estudiante_id"]),
            int(mat["carrera_id"]) if mat["carrera_id"] is not None else None,
        )
        db.commit()

        emit_entity_event(
            entity="matricula",
            action="deleted",
            record_id=matriculacion_id,
            user_id=current_user["user_id"],
            module="matriculaciones",
            related_modules=["dashboard", "estudiantes", "ofertas"],
            allowed_role_codes=ACADEMIC_ROLE_CODES,
        )
        return

    # 2. Si no es cabecera, probar si es una inscripción puntual
    existing = db.execute(
        text("SELECT id, estudiante_id FROM sgetecba.inscripciones WHERE id = :id AND eliminado_en IS NULL"),
        {"id": matriculacion_id},
    ).mappings().first()
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Matriculación no encontrada.")

    db.execute(
        text("""
            UPDATE sgetecba.inscripciones
            SET eliminado_en = NOW(),
                activo = FALSE,
                fecha_baja = COALESCE(fecha_baja, CURRENT_DATE),
                actualizado_en = NOW()
            WHERE id = :id
        """),
        {"id": matriculacion_id},
    )
    _sync_estudiante_tras_eliminar_matriculacion(db, int(existing["estudiante_id"]), None)
    db.commit()

    emit_entity_event(
        entity="inscripcion",
        action="deleted",
        record_id=matriculacion_id,
        user_id=current_user["user_id"],
        module="matriculaciones",
        related_modules=["dashboard", "estudiantes", "ofertas"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )


def _build_kardex_data(db: Session, matriculacion_id: int) -> dict | None:
    header = db.execute(
        text("""
            SELECT
                m.id,
                m.numero_matricula,
                m.fecha_matricula,
                m.tipo_inscripcion,
                e.id                    AS estudiante_id,
                e.codigo_estudiante,
                e.cedula_identidad,
                e.emision_ci,
                e.extension_ci,
                e.nombres,
                e.apellido_paterno,
                e.apellido_materno,
                e.nombre_completo,
                e.fecha_nacimiento,
                e.phone,
                e.correo,
                e.correo_institucional,
                e.direccion,
                ee.nombre               AS estado_estudiante,
                c.nombre                AS carrera_nombre,
                c.codigo                AS carrera_codigo,
                f.nombre                AS facultad_nombre,
                ma.nombre               AS modalidad_nombre,
                pa.nombre               AS periodo_nombre,
                pa.fecha_inicio,
                pa.fecha_fin,
                t.nombre                AS turno_nombre,
                g.nombre                AS grupo_nombre
            FROM sgetecba.matriculaciones m
            JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.carreras c ON c.id = m.carrera_id
            LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id
            LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = c.modalidad_academica_id
            JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
            LEFT JOIN sgetecba.grupos g ON g.id = m.grupo_id
            WHERE m.id = :id AND m.eliminado_en IS NULL
        """),
        {"id": matriculacion_id},
    ).mappings().first()
    if not header:
        return None

    materias_rows = db.execute(
        text("""
            SELECT
                oa.asignatura_id,
                a.codigo,
                a.nombre,
                na.nombre AS nivel_nombre,
                t.nombre AS turno_nombre,
                g.nombre AS grupo_nombre,
                COALESCE(ei.nombre, 'INSCRITO') AS estado_inscripcion,
                h.dia_semana,
                to_char(h.hora_inicio, 'HH24:MI') AS hora_inicio,
                to_char(h.hora_fin, 'HH24:MI') AS hora_fin,
                COALESCE(p.horas, a.horas_semanales, 0) AS horas
            FROM sgetecba.inscripciones i
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
            JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
            LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
            LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
            LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
            LEFT JOIN sgetecba.horario_clases h
                ON h.oferta_asignatura_id = oa.id
               AND h.eliminado_en IS NULL AND h.activo = TRUE
            LEFT JOIN sgetecba.pensum p
                ON p.carrera_id = oa.carrera_id
               AND p.asignatura_id = oa.asignatura_id
               AND p.malla_id = (
                   SELECT id FROM sgetecba.mallas_curriculares
                   WHERE activo = TRUE ORDER BY id DESC LIMIT 1
               )
               AND p.eliminado_en IS NULL
            WHERE i.matriculacion_id = :id AND i.eliminado_en IS NULL
            ORDER BY na.id NULLS LAST, a.nombre, t.nombre, g.nombre,
                     h.dia_semana NULLS LAST, h.hora_inicio NULLS LAST
        """),
        {"id": matriculacion_id},
    ).mappings().all()

    dias = ["", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
    materias_map: dict[int, dict] = {}
    for row in materias_rows:
        aid = int(row["asignatura_id"])
        item = materias_map.setdefault(aid, {
            "codigo": row["codigo"],
            "nombre": row["nombre"],
            "nivel_nombre": row["nivel_nombre"],
            "estado_inscripcion": row["estado_inscripcion"],
            "horas": int(row["horas"] or 0),
            "turnos": [],
            "grupos": [],
            "horarios": [],
            "horas_rango": [],
            "_horarios_vistos": set(),
        })
        turno = (row["turno_nombre"] or "").strip()
        grupo = (row["grupo_nombre"] or "").strip()
        if turno and turno not in item["turnos"]:
            item["turnos"].append(turno)
        if grupo and grupo not in item["grupos"]:
            item["grupos"].append(grupo)
        if row["hora_inicio"]:
            dia = dias[int(row["dia_semana"])] if row["dia_semana"] else ""
            horario_txt = f"{dia} {row['hora_inicio']}–{row['hora_fin']}".strip()
            if horario_txt not in item["_horarios_vistos"]:
                item["_horarios_vistos"].add(horario_txt)
                item["horarios"].append(horario_txt)
            rango = f"{row['hora_inicio']}–{row['hora_fin']}".strip()
            if rango not in item["horas_rango"]:
                item["horas_rango"].append(rango)

    # Fallback para matrículas: turno/grupo mayoritario entre las materias, cabecera o estudiante
    turno_counts: dict[str, int] = {}
    grupo_counts: dict[str, int] = {}
    for item in materias_map.values():
        turno = item["turnos"][0] if item["turnos"] else ""
        grupo = item["grupos"][0] if item["grupos"] else ""
        if turno:
            turno_counts[turno] = turno_counts.get(turno, 0) + 1
        if grupo:
            grupo_counts[grupo] = grupo_counts.get(grupo, 0) + 1

    turno_est = db.execute(
        text("SELECT t.nombre FROM sgetecba.estudiantes e JOIN sgetecba.turnos t ON t.id = e.turno_id WHERE e.id = :eid"),
        {"eid": header["estudiante_id"]},
    ).scalar()
    grupo_est = db.execute(
        text("SELECT g.nombre FROM sgetecba.estudiantes e JOIN sgetecba.grupos g ON g.id = e.grupo_id WHERE e.id = :eid"),
        {"eid": header["estudiante_id"]},
    ).scalar()

    turno_final = header.get("turno_nombre") or (
        max(turno_counts, key=turno_counts.get) if turno_counts else turno_est or "Por asignar"
    )
    grupo_final = header.get("grupo_nombre") or (
        max(grupo_counts, key=grupo_counts.get) if grupo_counts else grupo_est or "Por asignar"
    )

    # Si alguna materia quedó sin turno u horario (por estar en oferta base o asignada sin horario docente),
    # resolver automáticamente contra la oferta planificada del período para ese turno/materia.
    for aid, item in materias_map.items():
        if not item["turnos"] or not item["horarios"]:
            fallback_h = db.execute(
                text("""
                    SELECT t.nombre AS turno_nombre, g.nombre AS grupo_nombre,
                           h.dia_semana, to_char(h.hora_inicio, 'HH24:MI') AS hora_inicio,
                           to_char(h.hora_fin, 'HH24:MI') AS hora_fin
                    FROM sgetecba.ofertas_asignaturas oa
                    JOIN sgetecba.turnos t ON t.id = oa.turno_id
                    LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
                    JOIN sgetecba.horario_clases h
                        ON h.oferta_asignatura_id = oa.id
                       AND h.eliminado_en IS NULL AND h.activo = TRUE
                    WHERE oa.asignatura_id = :aid
                      AND oa.carrera_id = :cid
                      AND oa.periodo_academico_id = :pid
                      AND oa.eliminado_en IS NULL
                    ORDER BY (CASE WHEN CAST(:turno AS TEXT) IS NOT NULL AND t.nombre ILIKE :turno THEN 0 ELSE 1 END),
                             (CASE WHEN CAST(:grupo AS TEXT) IS NOT NULL AND g.nombre ILIKE :grupo THEN 0 ELSE 1 END),
                             h.dia_semana NULLS LAST, h.hora_inicio NULLS LAST
                    LIMIT 1
                """),
                {
                    "aid": aid,
                    "cid": header["carrera_id"],
                    "pid": header["periodo_academico_id"],
                    "turno": turno_final if turno_final != "Por asignar" else None,
                    "grupo": grupo_final if grupo_final != "Por asignar" else None,
                },
            ).mappings().first()
            if fallback_h:
                if fallback_h["turno_nombre"] and fallback_h["turno_nombre"] not in item["turnos"]:
                    item["turnos"].append(fallback_h["turno_nombre"])
                if fallback_h["grupo_nombre"] and fallback_h["grupo_nombre"] not in item["grupos"]:
                    item["grupos"].append(fallback_h["grupo_nombre"])
                if fallback_h["hora_inicio"]:
                    dia = dias[int(fallback_h["dia_semana"])] if fallback_h["dia_semana"] else ""
                    horario_txt = f"{dia} {fallback_h['hora_inicio']}–{fallback_h['hora_fin']}".strip()
                    if horario_txt not in item["_horarios_vistos"]:
                        item["_horarios_vistos"].add(horario_txt)
                        item["horarios"].append(horario_txt)
                    rango = f"{fallback_h['hora_inicio']}–{fallback_h['hora_fin']}".strip()
                    if rango not in item["horas_rango"]:
                        item["horas_rango"].append(rango)

    materias = []
    for item in materias_map.values():
        materias.append({
            "codigo": item["codigo"],
            "nombre": item["nombre"],
            "nivel_nombre": item["nivel_nombre"],
            "estado_inscripcion": item["estado_inscripcion"],
            "horas": item["horas"],
            "turno_nombre": " / ".join(item["turnos"]),
            "grupo_nombre": " / ".join(item["grupos"]),
            "horario": " / ".join(item["horarios"]),
            "horas_rango": " / ".join(item["horas_rango"]),
        })

    foto_path = None
    student_dir = os.path.join(_UPLOADS_BASE, str(header["estudiante_id"]))
    if os.path.isdir(student_dir):
        for fname in os.listdir(student_dir):
            base, _ = os.path.splitext(fname)
            if base.lower() == "perfil":
                foto_path = os.path.join(student_dir, fname)
                break

    fecha = header.get("fecha_matricula") or date.today()
    numero = header.get("numero_matricula") or f"MAT-{fecha.year}-{header['id']:06d}"

    return {
        "numero_matricula": numero,
        "fecha_matricula": str(fecha),
        "tipo_inscripcion": header.get("tipo_inscripcion"),
        "estudiante": {
            "id": header["estudiante_id"],
            "codigo_estudiante": header.get("codigo_estudiante"),
            "cedula_identidad": header.get("cedula_identidad"),
            "emision_ci": header.get("emision_ci"),
            "extension_ci": header.get("extension_ci"),
            "nombres": header.get("nombres"),
            "apellido_paterno": header.get("apellido_paterno"),
            "apellido_materno": header.get("apellido_materno"),
            "nombre_completo": header.get("nombre_completo"),
            "fecha_nacimiento": str(header["fecha_nacimiento"]) if header.get("fecha_nacimiento") else None,
            "telefono": header.get("phone"),
            "correo": header.get("correo_institucional") or header.get("correo"),
            "correo_institucional": header.get("correo_institucional") or header.get("correo"),
            "direccion": header.get("direccion"),
            "estado": header.get("estado_estudiante"),
            "foto_path": foto_path,
        },
        "carrera": {
            "nombre": header.get("carrera_nombre"),
            "codigo": header.get("carrera_codigo"),
            "facultad": header.get("facultad_nombre"),
            "modalidad": header.get("modalidad_nombre"),
        },
        "periodo": {
            "nombre": header.get("periodo_nombre"),
            "fecha_inicio": str(header["fecha_inicio"]) if header.get("fecha_inicio") else None,
            "fecha_fin": str(header["fecha_fin"]) if header.get("fecha_fin") else None,
        },
        "turno": turno_final,
        "grupo": grupo_final,
        "materias": [
            {
                **dict(m),
                "horario": m.get("horario") or "Por asignar",
            }
            for m in materias
        ],
        "total_materias": len(materias),
        "total_horas": sum(int(m.get("horas") or 0) for m in materias),
        "generado": str(date.today()),
    }


@router.get("/{matriculacion_id}/kardex-pdf")
def descargar_kardex_pdf(
    matriculacion_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*INSCRIPTION_ROLES)),
) -> Response:
    data = _build_kardex_data(db, matriculacion_id)
    if not data:
        raise HTTPException(status_code=404, detail="Matrícula no encontrada.")

    from app.services.kardex_inscripcion_pdf import generar_kardex_inscripcion_pdf

    pdf_bytes = generar_kardex_inscripcion_pdf(data)
    nombre = f"Programacion_Estudiantil_{data['numero_matricula']}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )



