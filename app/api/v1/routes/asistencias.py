import logging
from datetime import date
from math import ceil
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ATTENDANCE_READ_ROLES, ATTENDANCE_WRITE_ROLES
from app.crud.asistencias_crud import (
    create_asistencia,
    delete_asistencia,
    get_asistencia_by_id,
    list_estados_asistencia,
    update_asistencia,
)
from app.schemas.asistencias import AsistenciaCreate, AsistenciaDetailRead, AsistenciaUpdate, EstadoAsistenciaRead
from app.schemas.common import (
    AsistenciaMateriaConAsistencia,
    AsistenciaRead,
    PageMeta,
    PaginatedResponse,
)
from app.services.asistencias_filtros import build_asistencia_filtros

router = APIRouter()
logger = logging.getLogger(__name__)

_ROLES_LECTURA   = ATTENDANCE_READ_ROLES
_ROLES_ESCRITURA = ATTENDANCE_WRITE_ROLES


class ReporteAsistenciaAlumno(BaseModel):
    estudiante_id: int
    oferta_asignatura_id: int
    nombre_completo: str
    cedula_identidad: str | None = None
    codigo_estudiante: str | None = None
    carrera_nombre: str | None = None
    asignatura_nombre: str | None = None
    total_sesiones: int
    total_presentes: int
    total_faltas: int
    total_licencias: int
    porcentaje_asistencia: float
    estado_estudiante: str | None = None
    en_riesgo_abandono: bool = False


@router.get("/estados", response_model=list[EstadoAsistenciaRead])
def get_estados_asistencia(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
) -> list[EstadoAsistenciaRead]:
    return list_estados_asistencia(db=db)


@router.get("/informe/pdf")
def informe_pdf_asistencias(
    fecha_desde: date | None = Query(default=None),
    fecha_hasta: date | None = Query(default=None),
    estudiante_id: int | None = Query(default=None),
    oferta_asignatura_id: int | None = Query(default=None),
    estudiante_q: str | None = Query(default=None),
    periodo_ids: list[int] | None = Query(default=None),
    carrera_ids: list[int] | None = Query(default=None),
    asignatura_nombres: list[str] | None = Query(default=None),
    estados: list[Literal["PRESENTE", "FALTA", "JUSTIFICADO", "RETRASO", "LICENCIA", "CONGELADO", "ABANDONO"]] | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
) -> Response:
    from app.services.asistencias_pdf import generar_pdf_asistencias
    pdf_bytes = generar_pdf_asistencias(
        db=db,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        estudiante_id=estudiante_id,
        oferta_asignatura_id=oferta_asignatura_id,
        estudiante_q=estudiante_q,
        periodo_ids=periodo_ids,
        carrera_ids=carrera_ids,
        asignatura_nombres=asignatura_nombres,
        estados=estados,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": "inline; filename=informe_asistencias.pdf"},
    )


@router.get("/planilla-libro/pdf")
def planilla_libro_pdf(
    oferta_asignatura_id: int = Query(...),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
) -> Response:
    """
    PDF tipo libro de asistencia imprimible — todas las sesiones de la oferta
    con celdas vacías para llenar a mano. Se imprime al inicio del período.
    """
    from app.services.planilla_libro import generar_planilla_libro
    pdf_bytes = generar_planilla_libro(db=db, oferta_asignatura_id=oferta_asignatura_id)
    if not pdf_bytes:
        raise HTTPException(status_code=404, detail="Oferta no encontrada o sin sesiones.")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": "inline; filename=planilla_asistencia.pdf"},
    )


@router.get("/historial-libro/pdf")
def historial_libro_pdf(
    oferta_asignatura_id: int = Query(...),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
) -> Response:
    """
    PDF tipo libro de asistencia con datos reales — solo sesiones cerradas.
    Muestra A/F/L/T con colores por celda.
    """
    from app.services.planilla_libro import generar_historial_libro
    pdf_bytes = generar_historial_libro(db=db, oferta_asignatura_id=oferta_asignatura_id)
    if not pdf_bytes:
        raise HTTPException(status_code=404, detail="Oferta no encontrada o sin sesiones cerradas.")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": "inline; filename=historial_asistencia.pdf"},
    )


@router.get("/historial-libro/excel")
def historial_libro_excel(
    oferta_asignatura_id: int | None = Query(default=None),
    oferta_asignatura_ids: list[int] | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
) -> Response:
    """Excel del historial detallado, con una columna por fecha de clase."""
    from app.services.planilla_libro import generar_historial_libro_excel, generar_historiales_libro_excel
    ids = oferta_asignatura_ids or ([oferta_asignatura_id] if oferta_asignatura_id is not None else [])
    try:
        excel_bytes = (
            generar_historiales_libro_excel(db=db, oferta_asignatura_ids=ids)
            if len(ids) > 1
            else generar_historial_libro_excel(db=db, oferta_asignatura_id=ids[0])
            if ids
            else b""
        )
    except Exception as exc:
        logger.exception("No se pudo generar el historial de asistencia Excel para ofertas %s", ids)
        raise HTTPException(status_code=500, detail="No se pudo generar el Excel del historial de asistencia.") from exc
    if not excel_bytes:
        raise HTTPException(status_code=404, detail="Oferta no encontrada.")
    return Response(
        content=excel_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": (
                f"attachment; filename=historial_asistencia_oferta_{ids[0]}.xlsx"
                if len(ids) == 1
                else "attachment; filename=historial_asistencias.xlsx"
            )
        },
    )


@router.get("/reporte", response_model=PaginatedResponse[ReporteAsistenciaAlumno])
def reporte_asistencias(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    carrera_id: int | None = Query(default=None),
    oferta_asignatura_id: int | None = Query(default=None),
    periodo_academico_id: int | None = Query(default=None),
    nivel_academico_id: int | None = Query(default=None),
    turno_id: int | None = Query(default=None),
    estado: Literal["PRESENTE", "FALTA", "JUSTIFICADO", "RETRASO", "LICENCIA", "CONGELADO", "ABANDONO"] | None = Query(default=None),
    solo_en_riesgo: bool = Query(default=False),
    umbral_riesgo: float = Query(default=75.0, ge=0, le=100),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
) -> PaginatedResponse[ReporteAsistenciaAlumno]:
    filtros_oferta = ["oa.eliminado_en IS NULL"]
    filtros_estado: list[str] = []
    params: dict = {}

    if carrera_id:
        filtros_oferta.append("oa.carrera_id = :carrera_id")
        params["carrera_id"] = carrera_id
    if oferta_asignatura_id:
        filtros_oferta.append("oa.id = :oferta_asignatura_id")
        params["oferta_asignatura_id"] = oferta_asignatura_id
    if periodo_academico_id:
        filtros_oferta.append("oa.periodo_academico_id = :periodo_academico_id")
        params["periodo_academico_id"] = periodo_academico_id
    if nivel_academico_id:
        filtros_oferta.append("oa.nivel_academico_id = :nivel_academico_id")
        params["nivel_academico_id"] = nivel_academico_id
    if turno_id:
        filtros_oferta.append("oa.turno_id = :turno_id")
        params["turno_id"] = turno_id

    if estado == "CONGELADO":
        filtros_estado.append("UPPER(COALESCE(ee.nombre, '')) LIKE '%CONGELAD%'")
    elif estado:
        condiciones_estado = {
            "PRESENTE": "UPPER(COALESCE(ea_estado.nombre, '')) LIKE '%PRESENTE%'",
            "FALTA": (
                "UPPER(COALESCE(ea_estado.nombre, '')) LIKE '%AUSENTE%' "
                "AND UPPER(COALESCE(ea_estado.nombre, '')) NOT LIKE '%JUSTIFICADO%'"
            ),
            "JUSTIFICADO": "UPPER(COALESCE(ea_estado.nombre, '')) LIKE '%JUSTIFICADO%'",
            "RETRASO": (
                "UPPER(COALESCE(ea_estado.nombre, '')) LIKE '%TARDANZA%' "
                "OR UPPER(COALESCE(ea_estado.nombre, '')) LIKE '%RETRASO%'"
            ),
            "LICENCIA": (
                "UPPER(COALESCE(ea_estado.nombre, '')) LIKE '%JUSTIFICADO%' "
                "OR UPPER(COALESCE(ee.nombre, '')) LIKE '%LICENCIA%'"
            ),
            "ABANDONO": (
                "UPPER(COALESCE(ea_estado.nombre, '')) LIKE '%ABANDONO%' "
                "OR UPPER(COALESCE(ee.nombre, '')) LIKE '%ABANDONO%'"
            ),
        }
        filtros_estado.append(f"""
            EXISTS (
                SELECT 1
                FROM sgetecba.detalle_asistencia da_estado
                JOIN sgetecba.sesiones_asistencia sa_estado
                    ON sa_estado.id = da_estado.sesion_asistencia_id
                    AND sa_estado.eliminado_en IS NULL
                    AND sa_estado.estado_sesion != 'CANCELADA'
                LEFT JOIN sgetecba.estados_asistencia ea_estado
                    ON ea_estado.id = da_estado.estado_asistencia_id
                WHERE da_estado.estudiante_id = e.id
                    AND da_estado.eliminado_en IS NULL
                    AND sa_estado.oferta_asignatura_id = oa.id
                    AND ({condiciones_estado[estado]})
            )
        """)

    where_oferta = " AND ".join(filtros_oferta)
    where_estado = " AND " + " AND ".join(filtros_estado) if filtros_estado else ""

    having = ""
    if solo_en_riesgo:
        params["umbral"] = umbral_riesgo
        having = """
            HAVING ROUND(
                COUNT(CASE WHEN ea.cuenta_como_falta = false AND da.id IS NOT NULL THEN 1 END)::numeric
                * 100.0 / NULLIF(COUNT(DISTINCT sa.id), 0), 1
            ) < :umbral OR COUNT(DISTINCT sa.id) = 0
        """

    base_from = f"""
        FROM sgetecba.inscripciones i
        JOIN sgetecba.estudiantes e ON e.id = i.estudiante_id AND e.eliminado_en IS NULL
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id AND {where_oferta}
        JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        LEFT JOIN sgetecba.sesiones_asistencia sa ON sa.oferta_asignatura_id = oa.id
            AND sa.eliminado_en IS NULL AND sa.estado_sesion != 'CANCELADA'
        LEFT JOIN sgetecba.detalle_asistencia da ON da.sesion_asistencia_id = sa.id
            AND da.estudiante_id = e.id AND da.eliminado_en IS NULL
        LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
        WHERE i.eliminado_en IS NULL AND i.activo = true{where_estado}
        GROUP BY e.id, e.nombre_completo, e.cedula_identidad, e.codigo_estudiante,
                 c.nombre, asig.nombre, ee.nombre, oa.id
        {having}
    """

    total = db.execute(
        text(f"SELECT COUNT(*) FROM (SELECT e.id {base_from}) sub"),
        params,
    ).scalar() or 0
    total_pages = ceil(total / page_size) if total else 0

    params["offset"] = (page - 1) * page_size
    params["limit"] = page_size

    rows = db.execute(text(f"""
        SELECT
            e.id                                                                    AS estudiante_id,
            oa.id                                                                   AS oferta_asignatura_id,
            e.nombre_completo,
            e.cedula_identidad,
            e.codigo_estudiante,
            c.nombre                                                                AS carrera_nombre,
            asig.nombre                                                             AS asignatura_nombre,
            COUNT(DISTINCT sa.id)                                                   AS total_sesiones,
            COUNT(CASE WHEN ea.cuenta_como_falta = false AND da.id IS NOT NULL THEN 1 END) AS total_presentes,
            COUNT(CASE WHEN ea.cuenta_como_falta = true THEN 1 END)                AS total_faltas,
            COUNT(CASE WHEN ea.codigo IN ('JUSTIFICADO', 'LICENCIA') THEN 1 END)   AS total_licencias,
            ROUND(
                COUNT(CASE WHEN ea.cuenta_como_falta = false AND da.id IS NOT NULL THEN 1 END)::numeric
                * 100.0 / NULLIF(COUNT(DISTINCT sa.id), 0), 1
            )                                                                       AS porcentaje_asistencia,
            ee.nombre                                                               AS estado_estudiante
        {base_from}
        ORDER BY e.nombre_completo
        OFFSET :offset LIMIT :limit
    """), params).mappings().all()

    items_reporte = []
    for r in rows:
        faltas_num = int(r["total_faltas"] or 0)
        pct_num = float(r["porcentaje_asistencia"] or 0)
        en_riesgo = bool((faltas_num >= 3 and pct_num < 75.0) or faltas_num >= 4)
        items_reporte.append(
            ReporteAsistenciaAlumno(
                estudiante_id=int(r["estudiante_id"]),
                oferta_asignatura_id=int(r["oferta_asignatura_id"]),
                nombre_completo=r["nombre_completo"] or "",
                cedula_identidad=r.get("cedula_identidad"),
                codigo_estudiante=r.get("codigo_estudiante"),
                carrera_nombre=r.get("carrera_nombre"),
                asignatura_nombre=r.get("asignatura_nombre"),
                total_sesiones=int(r["total_sesiones"] or 0),
                total_presentes=int(r["total_presentes"] or 0),
                total_faltas=faltas_num,
                total_licencias=int(r["total_licencias"] or 0),
                porcentaje_asistencia=pct_num,
                estado_estudiante=r.get("estado_estudiante"),
                en_riesgo_abandono=en_riesgo,
            )
        )

    return PaginatedResponse(
        items=items_reporte,
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=total_pages),
    )


@router.get("", response_model=PaginatedResponse[AsistenciaRead])
def get_asistencias(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    fecha_desde: date | None = Query(default=None),
    fecha_hasta: date | None = Query(default=None),
    carrera_id: int | None = Query(default=None),
    periodo_academico_id: int | None = Query(default=None),
    periodo_ids: list[int] | None = Query(default=None),
    carrera_ids: list[int] | None = Query(default=None),
    asignatura_nombres: list[str] | None = Query(default=None),
    estados: list[Literal["PRESENTE", "FALTA", "JUSTIFICADO", "RETRASO", "LICENCIA", "CONGELADO", "ABANDONO"]] | None = Query(default=None),
    oferta_asignatura_id: int | None = Query(default=None),
    sesion_asistencia_id: int | None = Query(default=None, description="Filtrar por sesión específica"),
    estudiante_id: int | None = Query(default=None),
    estudiante_q: str | None = Query(default=None, description="Buscar por nombre o CI del estudiante"),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
) -> PaginatedResponse[AsistenciaRead]:
    where, params = build_asistencia_filtros(
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        carrera_id=carrera_id,
        periodo_academico_id=periodo_academico_id,
        periodo_ids=periodo_ids,
        carrera_ids=carrera_ids,
        oferta_asignatura_id=oferta_asignatura_id,
        estudiante_id=estudiante_id,
        estudiante_q=estudiante_q,
        asignatura_nombres=asignatura_nombres,
        estados=estados,
    )
    if sesion_asistencia_id is not None:
        where += " AND da.sesion_asistencia_id = :sesion_asistencia_id"
        params["sesion_asistencia_id"] = sesion_asistencia_id

    total = db.execute(
        text(f"""
            SELECT COUNT(1)
            FROM sgetecba.detalle_asistencia da
            JOIN sgetecba.sesiones_asistencia sa ON sa.id = da.sesion_asistencia_id
                AND sa.eliminado_en IS NULL
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
                AND oa.eliminado_en IS NULL
            JOIN sgetecba.estudiantes e ON e.id = da.estudiante_id
                AND e.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
            LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
            WHERE {where}
        """),
        params,
    ).scalar_one()

    total_pages = ceil(total / page_size) if total else 0

    rows = db.execute(
        text(f"""
            SELECT
                da.id,
                da.sesion_asistencia_id,
                sa.oferta_asignatura_id,
                sa.fecha_clase                          AS fecha,
                da.estudiante_id,
                COALESCE(e.nombre_completo, '')         AS estudiante_nombre,
                COALESCE(e.codigo_estudiante, '')       AS codigo_estudiante,
                COALESCE(asig.nombre, '')               AS asignatura_nombre,
                da.estado_asistencia_id,
                ea.nombre                               AS estado_asistencia,
                da.observacion,
                ee.nombre                               AS estado_estudiante
            FROM sgetecba.detalle_asistencia da
            JOIN sgetecba.sesiones_asistencia sa ON sa.id = da.sesion_asistencia_id
                AND sa.eliminado_en IS NULL
            JOIN sgetecba.estudiantes e ON e.id = da.estudiante_id
                AND e.eliminado_en IS NULL
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
                AND oa.eliminado_en IS NULL
            JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
            LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
            WHERE {where}
            ORDER BY sa.fecha_clase DESC, e.nombre_completo ASC
            OFFSET :offset LIMIT :limit
        """),
        {**params, "offset": (page - 1) * page_size, "limit": page_size},
    ).mappings().all()

    materias_por_estudiante: dict[int, list[AsistenciaMateriaConAsistencia]] = {}
    if rows:
        estudiante_ids = list({int(row["estudiante_id"]) for row in rows})
        materias_rows = db.execute(
            text(f"""
                SELECT DISTINCT
                    da.estudiante_id,
                    oa.id AS oferta_asignatura_id,
                    COALESCE(asig.nombre, '') AS asignatura_nombre
                FROM sgetecba.detalle_asistencia da
                JOIN sgetecba.sesiones_asistencia sa ON sa.id = da.sesion_asistencia_id
                    AND sa.eliminado_en IS NULL
                JOIN sgetecba.estudiantes e ON e.id = da.estudiante_id
                    AND e.eliminado_en IS NULL
                LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
                JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
                    AND oa.eliminado_en IS NULL
                JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
                LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
                WHERE {where}
                    AND da.estudiante_id = ANY(:student_ids)
                ORDER BY da.estudiante_id, asignatura_nombre, oa.id
            """),
            {**params, "student_ids": estudiante_ids},
        ).mappings().all()
        for materia_row in materias_rows:
            materias_por_estudiante.setdefault(int(materia_row["estudiante_id"]), []).append(
                AsistenciaMateriaConAsistencia(
                    oferta_asignatura_id=int(materia_row["oferta_asignatura_id"]),
                    asignatura_nombre=materia_row["asignatura_nombre"],
                )
            )

    return PaginatedResponse(
        items=[
            AsistenciaRead(
                id=row["id"],
                sesion_asistencia_id=row["sesion_asistencia_id"],
                oferta_asignatura_id=row["oferta_asignatura_id"],
                fecha=row["fecha"],
                estudiante_id=row["estudiante_id"],
                estudiante_nombre=row["estudiante_nombre"],
                codigo_estudiante=row["codigo_estudiante"],
                asignatura_nombre=row["asignatura_nombre"],
                estado_asistencia_id=row["estado_asistencia_id"],
                estado_asistencia=row["estado_asistencia"],
                observacion=row["observacion"],
                estado_estudiante=row["estado_estudiante"],
                materias_con_asistencia=materias_por_estudiante.get(int(row["estudiante_id"]), []),
            )
            for row in rows
        ],
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=total_pages),
    )


@router.post("", response_model=Any)
def registrar_asistencia(
    data: AsistenciaCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ESCRITURA)),
):
    try:
        result = create_asistencia(db=db, data=data)
        return result
    except ValueError as e:
        return JSONResponse(content={"ok": False, "error": str(e)})
    except IntegrityError:
        db.rollback()
        return JSONResponse(
            content={"ok": False, "error": "Ya existe un registro de asistencia para este estudiante en esta sesión."}
        )


@router.get("/reporte-riesgo")
def reporte_riesgo_por_carrera(
    periodo_academico_id: Optional[int] = Query(None),
    periodo_ids: Optional[str] = Query(None, description="IDs de períodos académicos separados por coma"),
    carrera_ids: Optional[str] = Query(None, description="IDs de carreras separados por coma"),
    fecha_inicio: Optional[date] = Query(None),
    fecha_fin: Optional[date] = Query(None),
    min_faltas: int = Query(3, ge=1),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
):
    """Reporte gerencial de asistencia por carrera (gráfica) y nómina de estudiantes con faltas críticas."""
    filtros = ["sa.eliminado_en IS NULL", "sa.estado_sesion != 'CANCELADA'", "oa.eliminado_en IS NULL"]
    params: dict = {"min_faltas": min_faltas}
    ids_carrera_parseados: list[int] = []

    if periodo_ids:
        pids_parsed = [int(x.strip()) for x in periodo_ids.split(",") if x.strip().isdigit()]
        if pids_parsed:
            filtros.append("oa.periodo_academico_id = ANY(:periodo_ids)")
            params["periodo_ids"] = pids_parsed
    elif periodo_academico_id:
        filtros.append("oa.periodo_academico_id = :periodo_id")
        params["periodo_id"] = periodo_academico_id

    if carrera_ids:
        ids_carrera_parseados = [int(x.strip()) for x in carrera_ids.split(",") if x.strip().isdigit()]
        if ids_carrera_parseados:
            params["carrera_ids"] = ids_carrera_parseados

    if fecha_inicio:
        filtros.append("sa.fecha_clase >= :fecha_inicio")
        params["fecha_inicio"] = fecha_inicio

    if fecha_fin:
        filtros.append("sa.fecha_clase <= :fecha_fin")
        params["fecha_fin"] = fecha_fin

    filtros_riesgo = filtros.copy()
    if ids_carrera_parseados:
        filtros_riesgo.append("oa.carrera_id = ANY(:carrera_ids)")

    where_sql = " AND ".join(filtros)
    where_riesgo_sql = " AND ".join(filtros_riesgo)

    # 1. Resumen por carrera para gráfica de barras/columnas
    carrera_sql = text(f"""
        SELECT
            c.id AS carrera_id,
            COALESCE(c.nombre, 'Sin carrera') AS carrera_nombre,
            COUNT(da.id) AS total_registros,
            COUNT(CASE WHEN UPPER(COALESCE(ea.codigo, '')) IN ('PRESENTE', 'P') THEN 1 END) AS presentes,
            COUNT(CASE WHEN UPPER(COALESCE(ea.codigo, '')) IN ('RETRASO', 'R', 'TARDANZA') THEN 1 END) AS retrasos,
            COUNT(CASE WHEN UPPER(COALESCE(ea.codigo, '')) IN ('LICENCIA', 'L', 'JUSTIFICADO') THEN 1 END) AS licencias,
            COUNT(CASE WHEN COALESCE(ea.cuenta_como_falta, FALSE) = TRUE
                         OR UPPER(COALESCE(ea.codigo, '')) IN ('FALTA', 'F', 'AUSENTE') THEN 1 END) AS faltas
        FROM sgetecba.sesiones_asistencia sa
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        JOIN sgetecba.detalle_asistencia da ON da.sesion_asistencia_id = sa.id AND da.eliminado_en IS NULL
        LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
        WHERE {where_sql}
        GROUP BY c.id, c.nombre
        ORDER BY faltas DESC, carrera_nombre ASC
    """)
    carrera_rows = db.execute(carrera_sql, params).mappings().all()
    por_carrera = []
    for r in carrera_rows:
        tot = int(r["total_registros"] or 0)
        faltas = int(r["faltas"] or 0)
        pct = round(((tot - faltas) * 100.0 / tot), 1) if tot > 0 else 100.0
        por_carrera.append({
            "carrera_id": r["carrera_id"],
            "carrera_nombre": r["carrera_nombre"],
            "total_registros": tot,
            "presentes": int(r["presentes"] or 0),
            "retrasos": int(r["retrasos"] or 0),
            "licencias": int(r["licencias"] or 0),
            "faltas": faltas,
            "porcentaje_asistencia": pct,
        })

    # 2. Nómina de estudiantes en riesgo (>= min_faltas, o >= 1 si es consulta de un solo día)
    umbral_efectivo = 1 if (fecha_inicio and fecha_fin and fecha_inicio == fecha_fin) else min_faltas
    params["umbral_efectivo"] = umbral_efectivo

    riesgo_sql = text(f"""
        SELECT
            e.id AS estudiante_id,
            e.nombre_completo,
            e.cedula_identidad,
            COALESCE(e.phone, '') AS phone,
            COALESCE(c.nombre, 'Sin carrera') AS carrera_nombre,
            asig.nombre AS asignatura_nombre,
            COUNT(da.id) AS total_sesiones,
            COUNT(CASE WHEN UPPER(COALESCE(ea.codigo, '')) IN ('PRESENTE', 'P') THEN 1 END) AS presentes,
            COUNT(CASE WHEN UPPER(COALESCE(ea.codigo, '')) IN ('RETRASO', 'R', 'TARDANZA') THEN 1 END) AS retrasos,
            COUNT(CASE WHEN UPPER(COALESCE(ea.codigo, '')) IN ('LICENCIA', 'L', 'JUSTIFICADO') THEN 1 END) AS licencias,
            COUNT(CASE WHEN COALESCE(ea.cuenta_como_falta, FALSE) = TRUE
                         OR UPPER(COALESCE(ea.codigo, '')) IN ('FALTA', 'F', 'AUSENTE') THEN 1 END) AS faltas
        FROM sgetecba.sesiones_asistencia sa
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
        JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        JOIN sgetecba.detalle_asistencia da ON da.sesion_asistencia_id = sa.id AND da.eliminado_en IS NULL
        JOIN sgetecba.estudiantes e ON e.id = da.estudiante_id AND e.eliminado_en IS NULL
        LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
        WHERE {where_riesgo_sql}
        GROUP BY e.id, e.nombre_completo, e.cedula_identidad, e.phone, c.nombre, asig.nombre
        HAVING COUNT(CASE WHEN COALESCE(ea.cuenta_como_falta, FALSE) = TRUE
                            OR UPPER(COALESCE(ea.codigo, '')) IN ('FALTA', 'F', 'AUSENTE') THEN 1 END) >= :umbral_efectivo
        ORDER BY faltas DESC, e.nombre_completo ASC
    """)
    riesgo_rows = db.execute(riesgo_sql, params).mappings().all()
    estudiantes_riesgo = []
    for r in riesgo_rows:
        tot = int(r["total_sesiones"] or 0)
        faltas = int(r["faltas"] or 0)
        pct = round(((tot - faltas) * 100.0 / tot), 1) if tot > 0 else 100.0
        estudiantes_riesgo.append({
            "estudiante_id": r["estudiante_id"],
            "nombre_completo": r["nombre_completo"],
            "cedula_identidad": r["cedula_identidad"],
            "phone": r["phone"],
            "carrera_nombre": r["carrera_nombre"],
            "asignatura_nombre": r["asignatura_nombre"],
            "total_sesiones": tot,
            "presentes": int(r["presentes"] or 0),
            "retrasos": int(r["retrasos"] or 0),
            "licencias": int(r["licencias"] or 0),
            "faltas": faltas,
            "porcentaje_asistencia": pct,
        })

    return {
        "umbral_aplicado": umbral_efectivo,
        "por_carrera": por_carrera,
        "estudiantes_riesgo": estudiantes_riesgo,
    }


@router.get("/{asistencia_id}", response_model=AsistenciaDetailRead)
def get_asistencia(
    asistencia_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
) -> AsistenciaDetailRead:
    asistencia = get_asistencia_by_id(db=db, asistencia_id=asistencia_id)
    if not asistencia:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asistencia no encontrada.")
    return asistencia


@router.put("/{asistencia_id}", response_model=Any)
def editar_asistencia(
    asistencia_id: int,
    data: AsistenciaUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ESCRITURA)),
):
    try:
        asistencia = update_asistencia(db=db, asistencia_id=asistencia_id, data=data)
    except IntegrityError:
        db.rollback()
        return JSONResponse(
            content={"ok": False, "error": "Conflicto al actualizar: dato duplicado."}
        )
    if not asistencia:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asistencia no encontrada.")
    return asistencia


@router.delete("/{asistencia_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_asistencia(
    asistencia_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ESCRITURA)),
) -> Response:
    eliminado = delete_asistencia(db=db, asistencia_id=asistencia_id)
    if not eliminado:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asistencia no encontrada.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
