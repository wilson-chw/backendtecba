from math import ceil

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, ROLE_ADMIN
from app.realtime.service import emit_entity_event
from app.schemas.common import (
    ModalidadAcademicaRead,
    PageMeta,
    PaginatedResponse,
    PeriodoAcademicoCreate,
    PeriodoAcademicoRead,
    PeriodoAcademicoUpdate,
)

router = APIRouter()

_ROLES_LECTURA = ACADEMIC_READ_ROLES
_ROLES_PERIODO = (ROLE_ADMIN,)

_SELECT_PERIODO = """
    SELECT
        p.id,
        p.codigo,
        p.nombre,
        p.modalidad_academica_id,
        m.nombre AS modalidad_nombre,
        p.fecha_inicio,
        p.fecha_fin,
        CASE
            WHEN p.activo IS FALSE THEN false
            WHEN p.fecha_inicio IS NOT NULL AND p.fecha_fin IS NOT NULL THEN
                CURRENT_DATE >= p.fecha_inicio AND CURRENT_DATE <= p.fecha_fin
            WHEN p.fecha_inicio IS NOT NULL AND CURRENT_DATE < p.fecha_inicio THEN false
            WHEN p.fecha_fin IS NOT NULL AND CURRENT_DATE > p.fecha_fin THEN false
            WHEN p.actual IS TRUE THEN true
            ELSE p.activo
        END AS actual,
        p.activo,
        p.anio_pensum,
        p.malla_id,
        mc.nombre AS malla_nombre,
        mc.codigo AS malla_codigo
    FROM sgetecba.periodos_academicos p
    LEFT JOIN sgetecba.modalidades_academicas m ON m.id = p.modalidad_academica_id
    LEFT JOIN sgetecba.mallas_curriculares mc ON mc.id = p.malla_id
"""

_WHERE_ACTIVO = """
    p.eliminado_en IS NULL
    AND p.activo = true
    AND (p.fecha_fin IS NULL OR p.fecha_fin >= CURRENT_DATE)
"""


@router.get("/modalidades", response_model=list[ModalidadAcademicaRead])
def get_modalidades(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
) -> list[ModalidadAcademicaRead]:
    rows = db.execute(
        text("SELECT id, nombre FROM sgetecba.modalidades_academicas ORDER BY id")
    ).mappings().all()
    return [ModalidadAcademicaRead.model_validate(dict(row)) for row in rows]


@router.get("", response_model=PaginatedResponse[PeriodoAcademicoRead])
def get_periodos(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    solo_activos: bool = Query(default=False),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
) -> PaginatedResponse[PeriodoAcademicoRead]:

    if solo_activos:
        where_count = f"WHERE {_WHERE_ACTIVO}"
        where_select = f"WHERE {_WHERE_ACTIVO}"
    else:
        where_count = "WHERE p.eliminado_en IS NULL"
        where_select = "WHERE p.eliminado_en IS NULL"

    total = db.execute(
        text(f"SELECT COUNT(*) FROM sgetecba.periodos_academicos p {where_count}")
    ).scalar() or 0

    total_pages = ceil(total / page_size) if total else 0

    rows = db.execute(
        text(_SELECT_PERIODO + f"{where_select} ORDER BY p.id DESC OFFSET :offset LIMIT :limit"),
        {"offset": (page - 1) * page_size, "limit": page_size},
    ).mappings().all()

    return PaginatedResponse(
        items=[PeriodoAcademicoRead.model_validate(dict(row)) for row in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=total_pages),
    )


@router.get("/{periodo_id}", response_model=PeriodoAcademicoRead)
def get_periodo(
    periodo_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
) -> PeriodoAcademicoRead:
    row = db.execute(
        text(_SELECT_PERIODO + "WHERE p.id = :id AND p.eliminado_en IS NULL"),
        {"id": periodo_id},
    ).mappings().first()

    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Período no encontrado.")

    return PeriodoAcademicoRead.model_validate(dict(row))


@router.post("", response_model=PeriodoAcademicoRead, status_code=status.HTTP_201_CREATED)
def crear_periodo(
    data: PeriodoAcademicoCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_PERIODO)),
) -> PeriodoAcademicoRead:

    existe = db.execute(
        text("SELECT id, eliminado_en FROM sgetecba.periodos_academicos WHERE codigo = :codigo LIMIT 1"),
        {"codigo": data.codigo},
    ).mappings().first()

    # Resolver malla curricular (usar la seleccionada o la malla activa vigente)
    malla_id_asignada = data.malla_id
    if not malla_id_asignada:
        malla_id_asignada = db.execute(
            text("SELECT id FROM sgetecba.mallas_curriculares WHERE activo = TRUE ORDER BY id DESC LIMIT 1")
        ).scalar()

    if existe:
        if existe["eliminado_en"] is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ya existe un período con ese código.")
        # Fue eliminado — restaurar con los nuevos datos
        db.execute(
            text("""
                UPDATE sgetecba.periodos_academicos
                SET nombre = :nombre,
                    modalidad_academica_id = :modalidad_academica_id,
                    fecha_inicio = :fecha_inicio,
                    fecha_fin = :fecha_fin,
                    anio_pensum = :anio_pensum,
                    malla_id = :malla_id,
                    activo = true,
                    eliminado_en = NULL,
                    actualizado_en = NOW()
                WHERE id = :id
            """),
            {
                "id": existe["id"],
                "nombre": data.nombre,
                "modalidad_academica_id": data.modalidad_academica_id,
                "fecha_inicio": data.fecha_inicio,
                "fecha_fin": data.fecha_fin,
                "anio_pensum": data.anio_pensum,
                "malla_id": malla_id_asignada,
            },
        )
        db.commit()
        nuevo_id = existe["id"]
    else:
        try:
            row = db.execute(
                text("""
                    INSERT INTO sgetecba.periodos_academicos
                        (codigo, nombre, modalidad_academica_id, fecha_inicio, fecha_fin, anio_pensum, malla_id, actual, activo, creado_en)
                    VALUES
                        (:codigo, :nombre, :modalidad_academica_id, :fecha_inicio, :fecha_fin, :anio_pensum, :malla_id, :actual, true, NOW())
                    RETURNING id
                """),
                {
                    "codigo": data.codigo,
                    "nombre": data.nombre,
                    "modalidad_academica_id": data.modalidad_academica_id,
                    "fecha_inicio": data.fecha_inicio,
                    "fecha_fin": data.fecha_fin,
                    "anio_pensum": data.anio_pensum,
                    "malla_id": malla_id_asignada,
                    "actual": data.actual,
                },
            ).mappings().first()
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", "") or ""
            if "codigo" in constraint:
                detail = "Ya existe un período con ese código."
            else:
                detail = "No se pudo crear el período por un conflicto de datos."
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)
        nuevo_id = row["id"]

    nuevo = db.execute(
        text(_SELECT_PERIODO + "WHERE p.id = :id"),
        {"id": nuevo_id},
    ).mappings().first()

    return PeriodoAcademicoRead.model_validate(dict(nuevo))


@router.put("/{periodo_id}", response_model=PeriodoAcademicoRead)
def actualizar_periodo(
    periodo_id: int,
    data: PeriodoAcademicoUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_PERIODO)),
) -> PeriodoAcademicoRead:

    existente = db.execute(
        text("SELECT id FROM sgetecba.periodos_academicos WHERE id = :id AND eliminado_en IS NULL"),
        {"id": periodo_id},
    ).first()
    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Período no encontrado.")

    campos = {k: v for k, v in data.model_dump(exclude_unset=True).items()}
    if not campos:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sin campos para actualizar.")

    if "actual" in campos:
        nuevo_actual = campos.pop("actual")
        if nuevo_actual:
            db.execute(text("UPDATE sgetecba.periodos_academicos SET actual = TRUE, activo = TRUE WHERE id = :id"), {"id": periodo_id})
        else:
            db.execute(text("UPDATE sgetecba.periodos_academicos SET actual = FALSE WHERE id = :id"), {"id": periodo_id})

    if campos:
        set_clause = ", ".join(f"{k} = :{k}" for k in campos)
        campos["id"] = periodo_id
        db.execute(
            text(f"""
                UPDATE sgetecba.periodos_academicos
                SET {set_clause}, actualizado_en = NOW()
                WHERE id = :id
            """),
            campos,
        )
    db.commit()

    actualizado = db.execute(
        text(_SELECT_PERIODO + "WHERE p.id = :id"),
        {"id": periodo_id},
    ).mappings().first()

    return PeriodoAcademicoRead.model_validate(dict(actualizado))


@router.post("/{periodo_id}/establecer-actual", response_model=PeriodoAcademicoRead)
def establecer_periodo_actual(
    periodo_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_PERIODO)),
) -> PeriodoAcademicoRead:
    """Marca este período como vigente. Pueden coexistir varios períodos vigentes."""
    row = db.execute(
        text("SELECT id FROM sgetecba.periodos_academicos WHERE id = :id AND eliminado_en IS NULL"),
        {"id": periodo_id},
    ).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Período no encontrado.")

    db.execute(text("UPDATE sgetecba.periodos_academicos SET actual = TRUE, activo = TRUE WHERE id = :id"), {"id": periodo_id})
    db.commit()

    actualizado = db.execute(
        text(_SELECT_PERIODO + "WHERE p.id = :id"),
        {"id": periodo_id},
    ).mappings().first()
    return PeriodoAcademicoRead.model_validate(dict(actualizado))


class CerrarPeriodoIn(BaseModel):
    desactivar_periodo: bool = True
    reiniciar_estados: bool = True


def _obtener_datos_cierre_periodo(db: Session, periodo_id: int) -> dict:
    """Extrae el consolidado de estudiantes, carreras, turnos, grupos y abandonos vinculados a un período."""
    periodo = db.execute(
        text("SELECT id, codigo, nombre, activo, actual FROM sgetecba.periodos_academicos WHERE id = :id AND eliminado_en IS NULL"),
        {"id": periodo_id},
    ).mappings().first()
    if not periodo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Período no encontrado.")

    estudiantes = db.execute(text("""
        WITH vinculo AS (
            SELECT DISTINCT estudiante_id, carrera_id, turno_id, grupo_id FROM sgetecba.matriculaciones WHERE periodo_academico_id = :pid AND eliminado_en IS NULL
            UNION
            SELECT DISTINCT i.estudiante_id, oa.carrera_id, oa.turno_id, oa.grupo_id 
            FROM sgetecba.inscripciones i
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
            WHERE oa.periodo_academico_id = :pid AND i.eliminado_en IS NULL
        )
        SELECT DISTINCT ON (e.id)
            e.id,
            e.nombre_completo,
            e.cedula_identidad,
            e.codigo_estudiante,
            COALESCE(c.nombre, 'Sin Carrera') as carrera_nombre,
            COALESCE(t.nombre, 'Sin Turno') as turno_nombre,
            COALESCE(g.codigo, 'Sin Grupo') as grupo_codigo,
            COALESCE(ee.codigo, 'ACTIVO') as estado_codigo,
            COALESCE(ee.nombre, 'Activo') as estado_nombre
        FROM vinculo v
        JOIN sgetecba.estudiantes e ON e.id = v.estudiante_id
        LEFT JOIN sgetecba.carreras c ON c.id = COALESCE(v.carrera_id, e.carrera_id)
        LEFT JOIN sgetecba.turnos t ON t.id = COALESCE(v.turno_id, e.turno_id)
        LEFT JOIN sgetecba.grupos g ON g.id = COALESCE(v.grupo_id, e.grupo_id)
        LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        WHERE e.eliminado_en IS NULL
        ORDER BY e.id, c.nombre;
    """), {"pid": periodo_id}).mappings().all()

    estados_count = {}
    carreras_map = {}
    turnos_grupos_map = {}

    for est in estudiantes:
        est_code = est["estado_codigo"]
        estados_count[est_code] = estados_count.get(est_code, 0) + 1

        carr = est["carrera_nombre"]
        if carr not in carreras_map:
            carreras_map[carr] = {
                "carrera_nombre": carr,
                "total": 0,
                "inscritos": 0,
                "abandonos": 0,
                "congelados": 0,
                "otros": 0,
            }
        carreras_map[carr]["total"] += 1
        if est_code == "INSCRITO":
            carreras_map[carr]["inscritos"] += 1
        elif est_code == "ABANDONO":
            carreras_map[carr]["abandonos"] += 1
        elif est_code == "CONGELADO":
            carreras_map[carr]["congelados"] += 1
        else:
            carreras_map[carr]["otros"] += 1

        tg_key = (carr, est["turno_nombre"], est["grupo_codigo"])
        turnos_grupos_map[tg_key] = turnos_grupos_map.get(tg_key, 0) + 1

    tg_list = []
    for (carr, turno, grupo), total in sorted(turnos_grupos_map.items()):
        tg_list.append({
            "carrera_nombre": carr,
            "turno_nombre": turno,
            "grupo_codigo": grupo,
            "total": total,
        })

    carreras_list = sorted(list(carreras_map.values()), key=lambda x: x["total"], reverse=True)

    t_ins = estados_count.get("INSCRITO", 0)
    t_aba = estados_count.get("ABANDONO", 0)
    t_con = estados_count.get("CONGELADO", 0)
    t_tot = len(estudiantes)
    t_otr = t_tot - (t_ins + t_aba + t_con)

    return {
        "periodo": dict(periodo),
        "resumen": {
            "total_estudiantes": t_tot,
            "total_inscriptos": t_ins,
            "total_abandonos": t_aba,
            "total_congelados": t_con,
            "total_otros": t_otr,
            "total_otros_estados": t_tot - t_ins,
        },
        "carreras": carreras_list,
        "turnos_grupos": tg_list,
    }


@router.get("/{periodo_id}/resumen-cierre")
def obtener_resumen_cierre_periodo(
    periodo_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
):
    """Retorna el resumen cuantitativo completo de estudiantes vinculados al ciclo previo a su cierre."""
    datos = _obtener_datos_cierre_periodo(db, periodo_id)
    p = datos["periodo"]
    r = datos["resumen"]
    return {
        "periodo_id": p["id"],
        "periodo_codigo": p["codigo"],
        "periodo_nombre": p["nombre"],
        "activo": p["activo"],
        "actual": p["actual"],
        "total_inscriptos": r["total_inscriptos"],
        "total_otros_estados": r["total_otros_estados"],
        "total_abandonos": r["total_abandonos"],
        "total_congelados": r["total_congelados"],
        "total_estudiantes": r["total_estudiantes"],
        "carreras": datos["carreras"],
        "turnos_grupos": datos["turnos_grupos"],
    }


@router.get("/{periodo_id}/reporte-rendimiento-pdf")
def descargar_reporte_rendimiento_pdf(
    periodo_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
):
    """Genera y descarga el informe de rendimiento académico por carrera, turno, grupo y materia."""
    from app.services.rendimiento_academico_service import obtener_datos_rendimiento_periodo
    from app.services.reporte_rendimiento_academico_pdf import generar_reporte_rendimiento_academico_pdf

    datos = obtener_datos_rendimiento_periodo(db, periodo_id)
    codigo = str(datos["periodo"].get("codigo") or f"P{periodo_id}").replace(" ", "_")
    pdf_bytes = generar_reporte_rendimiento_academico_pdf(datos)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename=Reporte_Rendimiento_Academico_{codigo}.pdf"
        },
    )


@router.get("/{periodo_id}/reporte-cierre-pdf")
def descargar_reporte_cierre_pdf(
    periodo_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_LECTURA)),
):
    """Genera y descarga el informe oficial en PDF del balance y cierre de gestión académica."""
    from app.services.reporte_cierre_gestion_pdf import generar_reporte_cierre_gestion_pdf

    datos = _obtener_datos_cierre_periodo(db, periodo_id)
    codigo = datos["periodo"].get("codigo", f"P{periodo_id}").replace(" ", "_")
    pdf_bytes = generar_reporte_cierre_gestion_pdf(datos)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename=Informe_Cierre_Gestion_{codigo}.pdf"
        },
    )


@router.post("/{periodo_id}/cerrar")
def cerrar_periodo_academico(
    periodo_id: int,
    data: CerrarPeriodoIn = CerrarPeriodoIn(),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*_ROLES_PERIODO)),
):
    """Cierra el ciclo del período académico y pasa los estudiantes inscriptos a 'Pendiente de Matrícula'."""
    periodo = db.execute(
        text("SELECT id, codigo, nombre, activo, actual FROM sgetecba.periodos_academicos WHERE id = :id AND eliminado_en IS NULL"),
        {"id": periodo_id},
    ).mappings().first()
    if not periodo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Período no encontrado.")

    estudiantes_actualizados = 0

    if data.reiniciar_estados:
        id_inscripto = db.execute(
            text("SELECT id FROM sgetecba.estados_estudiante WHERE codigo = 'INSCRITO'")
        ).scalar() or 12

        id_pendiente = db.execute(
            text("SELECT id FROM sgetecba.estados_estudiante WHERE codigo = 'PENDIENTE_MATRICULA'")
        ).scalar() or 13

        filtro_estudiantes = """
            SELECT DISTINCT estudiante_id FROM (
                SELECT estudiante_id FROM sgetecba.matriculaciones WHERE periodo_academico_id = :id AND eliminado_en IS NULL
                UNION
                SELECT i.estudiante_id FROM sgetecba.inscripciones i
                JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
                WHERE oa.periodo_academico_id = :id AND i.eliminado_en IS NULL
            ) t
        """

        res_update = db.execute(
            text(f"""
                UPDATE sgetecba.estudiantes
                SET estado_estudiante_id = :pendiente_id,
                    actualizado_en = now()
                WHERE id IN ({filtro_estudiantes})
                  AND estado_estudiante_id = :inscripto_id
                  AND eliminado_en IS NULL
            """),
            {
                "id": periodo_id,
                "inscripto_id": id_inscripto,
                "pendiente_id": id_pendiente,
            },
        )
        estudiantes_actualizados = res_update.rowcount or 0

    if data.desactivar_periodo:
        db.execute(
            text("UPDATE sgetecba.periodos_academicos SET actual = FALSE, activo = FALSE, actualizado_en = now() WHERE id = :id"),
            {"id": periodo_id},
        )

    db.commit()

    emit_entity_event(
        entity="periodo_academico",
        action="closed",
        record_id=periodo_id,
        user_id=current_user["user_id"],
        module="periodos",
        payload={
            "periodo_id": periodo_id,
            "periodo_nombre": periodo["nombre"],
            "desactivado": data.desactivar_periodo,
            "estudiantes_actualizados": estudiantes_actualizados,
        },
        related_modules=["dashboard", "matriculaciones", "estudiantes"],
        allowed_role_codes=list(_ROLES_LECTURA),
    )

    return {
        "ok": True,
        "periodo_id": periodo_id,
        "periodo_nombre": periodo["nombre"],
        "estudiantes_actualizados": estudiantes_actualizados,
        "mensaje": f"Período '{periodo['nombre']}' finalizado con éxito. Se actualizaron {estudiantes_actualizados} estudiantes a 'Pendiente de Matrícula'.",
    }


def _limpiar_dependencias_periodo(db: Session, periodo_id: int) -> None:
    """
    Elimina todo lo que depende de un período antes de borrarlo:
    inscripciones (incluidas las borradas lógicamente), matrículas,
    planificación, docentes y horarios. No borra el período.
    """
    inscripcion_filter = """
        SELECT i.id FROM sgetecba.inscripciones i
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
        WHERE oa.periodo_academico_id = :id
    """

    db.execute(text(f"DELETE FROM sgetecba.calificaciones WHERE inscripcion_id IN ({inscripcion_filter})"), {"id": periodo_id})
    db.execute(text(f"DELETE FROM sgetecba.faltas WHERE inscripcion_id IN ({inscripcion_filter})"), {"id": periodo_id})
    db.execute(text(f"DELETE FROM sgetecba.detalle_asistencia WHERE inscripcion_id IN ({inscripcion_filter})"), {"id": periodo_id})
    db.execute(text(f"UPDATE sgetecba.abandonos_estudiantes SET inscripcion_id = NULL WHERE inscripcion_id IN ({inscripcion_filter})"), {"id": periodo_id})

    db.execute(
        text("""
            DELETE FROM sgetecba.inscripciones
            WHERE oferta_asignatura_id IN (
                SELECT id FROM sgetecba.ofertas_asignaturas WHERE periodo_academico_id = :id
            )
        """),
        {"id": periodo_id},
    )
    db.execute(text("DELETE FROM sgetecba.matriculaciones WHERE periodo_academico_id = :id"), {"id": periodo_id})
    db.execute(text("UPDATE sgetecba.estudiantes SET periodo_ingreso_id = NULL WHERE periodo_ingreso_id = :id"), {"id": periodo_id})
    db.execute(text("UPDATE sgetecba.estudiante_carreras SET periodo_ingreso_id = NULL WHERE periodo_ingreso_id = :id"), {"id": periodo_id})

    db.execute(
        text("""
            DELETE FROM sgetecba.sesiones_asistencia
            WHERE oferta_asignatura_id IN (
                SELECT id FROM sgetecba.ofertas_asignaturas WHERE periodo_academico_id = :id
            )
        """),
        {"id": periodo_id},
    )
    db.execute(
        text("""
            DELETE FROM sgetecba.clases_planificadas
            WHERE oferta_asignatura_id IN (
                SELECT id FROM sgetecba.ofertas_asignaturas WHERE periodo_academico_id = :id
            )
        """),
        {"id": periodo_id},
    )
    db.execute(
        text("""
            DELETE FROM sgetecba.horario_clases
            WHERE oferta_asignatura_id IN (
                SELECT id FROM sgetecba.ofertas_asignaturas WHERE periodo_academico_id = :id
            )
        """),
        {"id": periodo_id},
    )
    db.execute(
        text("""
            DELETE FROM sgetecba.asignaciones_docente
            WHERE oferta_asignatura_id IN (
                SELECT id FROM sgetecba.ofertas_asignaturas WHERE periodo_academico_id = :id
            )
        """),
        {"id": periodo_id},
    )
    db.execute(text("DELETE FROM sgetecba.ofertas_asignaturas WHERE periodo_academico_id = :id"), {"id": periodo_id})
    db.execute(text("DELETE FROM sgetecba.cierres_gestion_caja WHERE periodo_academico_id = :id"), {"id": periodo_id})
    db.execute(text("UPDATE sgetecba.becas_estudiante SET periodo_academico_id = NULL WHERE periodo_academico_id = :id"), {"id": periodo_id})


@router.delete("/limpiar-todos", status_code=status.HTTP_200_OK)
def limpiar_todos_los_periodos(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_PERIODO)),
) -> dict:
    """Elimina físicamente todos los períodos académicos y sus planificaciones que no tengan alumnos inscritos."""
    # Buscar períodos sin inscripciones (incluyendo los que estaban en papelera o con eliminado_en)
    periodos = db.execute(
        text("""
            SELECT p.id, p.nombre FROM sgetecba.periodos_academicos p
            WHERE NOT EXISTS (
                SELECT 1 FROM sgetecba.inscripciones i
                JOIN sgetecba.ofertas_asignaturas o ON o.id = i.oferta_asignatura_id
                WHERE o.periodo_academico_id = p.id AND i.eliminado_en IS NULL
            )
        """)
    ).mappings().all()

    if not periodos:
        return {"ok": True, "eliminados": 0, "mensaje": "No hay períodos sin estudiantes inscritos para eliminar."}

    eliminados = 0
    for p in periodos:
        pid = p["id"]
        _limpiar_dependencias_periodo(db, pid)
        db.execute(text("DELETE FROM sgetecba.periodos_academicos WHERE id = :id"), {"id": pid})
        eliminados += 1

    db.commit()
    return {"ok": True, "eliminados": eliminados, "mensaje": f"Se eliminaron definitivamente {eliminados} período(s) de la base de datos."}


@router.delete("/{periodo_id}/planificacion", status_code=status.HTTP_200_OK)
def limpiar_planificacion_periodo(
    periodo_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_PERIODO)),
) -> dict:
    """Elimina todas las materias ofertadas, asignaciones de docentes y horarios de un período."""
    existente = db.execute(
        text("SELECT id, nombre FROM sgetecba.periodos_academicos WHERE id = :id"),
        {"id": periodo_id},
    ).mappings().first()
    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Período no encontrado.")

    inscritos = db.execute(
        text("""
            SELECT COUNT(i.id) FROM sgetecba.inscripciones i
            JOIN sgetecba.ofertas_asignaturas o ON o.id = i.oferta_asignatura_id
            WHERE o.periodo_academico_id = :id
              AND i.eliminado_en IS NULL
        """),
        {"id": periodo_id},
    ).scalar() or 0

    if inscritos > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"No se puede vaciar: el período tiene {inscritos} alumnos formalmente inscritos.",
        )

    _limpiar_dependencias_periodo(db, periodo_id)
    db.commit()

    return {"ok": True, "mensaje": f"Se eliminaron todas las asignaciones y materias del período {existente['nombre']}."}


@router.delete("/{periodo_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_periodo(
    periodo_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_PERIODO)),
) -> None:

    existente = db.execute(
        text("SELECT id FROM sgetecba.periodos_academicos WHERE id = :id"),
        {"id": periodo_id},
    ).first()
    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Período no encontrado.")

    # 1. Limpiar notas y dependencias del período antes de borrarlo
    db.execute(
        text("""
            DELETE FROM sgetecba.desglose_notas
            WHERE oferta_asignatura_id IN (
                SELECT id FROM sgetecba.ofertas_asignaturas WHERE periodo_academico_id = :id
            )
        """),
        {"id": periodo_id},
    )
    db.execute(
        text("""
            DELETE FROM sgetecba.calificaciones
            WHERE inscripcion_id IN (
                SELECT i.id FROM sgetecba.inscripciones i
                JOIN sgetecba.ofertas_asignaturas o ON o.id = i.oferta_asignatura_id
                WHERE o.periodo_academico_id = :id
            )
        """),
        {"id": periodo_id},
    )

    # 2. Limpiar también inscripciones, matrículas,
    #    planificación, docentes y horarios antes de borrar el período.
    _limpiar_dependencias_periodo(db, periodo_id)

    # 3. Eliminar físicamente el período de la tabla
    db.execute(
        text("DELETE FROM sgetecba.periodos_academicos WHERE id = :id"),
        {"id": periodo_id},
    )
    db.commit()