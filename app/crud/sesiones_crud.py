from datetime import date
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.schemas.sesiones import AlumnoParaSesionRead, SesionCreate, SesionRead, SesionUpdate

_SELECT_SESION = """
    SELECT
        sa.id,
        sa.oferta_asignatura_id,
        sa.asignacion_docente_id,
        sa.fecha_clase,
        sa.estado_sesion,
        sa.hora_inicio,
        sa.hora_fin,
        sa.observacion_general,
        asig.nombre AS asignatura_nombre,
        sa.creado_en,
        sa.actualizado_en
    FROM sgetecba.sesiones_asistencia sa
    JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
    JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
    WHERE sa.eliminado_en IS NULL
"""


def _serialize(row: dict) -> SesionRead:
    return SesionRead(
        id=int(row["id"]),
        oferta_asignatura_id=int(row["oferta_asignatura_id"]),
        asignacion_docente_id=row.get("asignacion_docente_id"),
        fecha_clase=row["fecha_clase"],
        estado_sesion=row.get("estado_sesion"),
        hora_inicio=row.get("hora_inicio"),
        hora_fin=row.get("hora_fin"),
        observacion_general=row.get("observacion_general"),
        asignatura_nombre=row.get("asignatura_nombre"),
        docente_nombre=None,
        creado_en=row["creado_en"],
        actualizado_en=row["actualizado_en"],
    )


def list_sesiones(
    db: Session,
    oferta_asignatura_id: int | None = None,
    asignacion_docente_id: int | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
) -> list[SesionRead]:
    filters = []
    params: dict = {}
    if oferta_asignatura_id:
        filters.append("sa.oferta_asignatura_id = :oferta_asignatura_id")
        params["oferta_asignatura_id"] = oferta_asignatura_id
    if asignacion_docente_id:
        filters.append("sa.asignacion_docente_id = :asignacion_docente_id")
        params["asignacion_docente_id"] = asignacion_docente_id
    if fecha_desde:
        filters.append("sa.fecha_clase >= :fecha_desde")
        params["fecha_desde"] = fecha_desde
    if fecha_hasta:
        filters.append("sa.fecha_clase <= :fecha_hasta")
        params["fecha_hasta"] = fecha_hasta

    extra = (" AND " + " AND ".join(filters)) if filters else ""
    rows = db.execute(
        text(f"{_SELECT_SESION}{extra} ORDER BY sa.fecha_clase DESC"),
        params,
    ).mappings().all()
    return [_serialize(r) for r in rows]


def get_sesion_by_id(db: Session, sesion_id: int) -> SesionRead | None:
    row = db.execute(
        text(f"{_SELECT_SESION} AND sa.id = :sesion_id LIMIT 1"),
        {"sesion_id": sesion_id},
    ).mappings().first()
    return _serialize(row) if row else None


def create_sesion(db: Session, data: SesionCreate) -> SesionRead:
    result = db.execute(
        text("""
            INSERT INTO sgetecba.sesiones_asistencia
                (oferta_asignatura_id, asignacion_docente_id, fecha_clase,
                 estado_sesion, hora_inicio, hora_fin, observacion_general)
            VALUES
                (:oferta_asignatura_id, :asignacion_docente_id, :fecha_clase,
                 :estado_sesion, :hora_inicio, :hora_fin, :observacion_general)
            RETURNING id
        """),
        {
            "oferta_asignatura_id": data.oferta_asignatura_id,
            "asignacion_docente_id": data.asignacion_docente_id,
            "fecha_clase": data.fecha_clase,
            "estado_sesion": data.estado_sesion,
            "hora_inicio": data.hora_inicio,
            "hora_fin": data.hora_fin,
            "observacion_general": data.observacion_general,
        },
    )
    db.commit()
    return get_sesion_by_id(db=db, sesion_id=result.scalar_one())


def update_sesion(db: Session, sesion_id: int, data: SesionUpdate) -> SesionRead | None:
    fields = data.model_dump(exclude_unset=True)
    if not fields:
        return get_sesion_by_id(db=db, sesion_id=sesion_id)
    set_clauses = ", ".join(f"{col} = :{col}" for col in fields)
    fields["sesion_id"] = sesion_id
    db.execute(
        text(f"""
            UPDATE sgetecba.sesiones_asistencia
            SET {set_clauses}, actualizado_en = now()
            WHERE id = :sesion_id AND eliminado_en IS NULL
        """),
        fields,
    )
    db.commit()
    return get_sesion_by_id(db=db, sesion_id=sesion_id)


def cambiar_estado_sesion(db: Session, sesion_id: int, estado: str) -> SesionRead | None:
    result = db.execute(
        text("""
            UPDATE sgetecba.sesiones_asistencia
            SET estado_sesion = :estado, actualizado_en = now()
            WHERE id = :sesion_id AND eliminado_en IS NULL
        """),
        {"estado": estado, "sesion_id": sesion_id},
    )
    db.commit()
    if not result.rowcount:
        return None
    return get_sesion_by_id(db=db, sesion_id=sesion_id)


def delete_sesion(db: Session, sesion_id: int) -> bool:
    result = db.execute(
        text("""
            UPDATE sgetecba.sesiones_asistencia
            SET eliminado_en = now(), actualizado_en = now()
            WHERE id = :sesion_id AND eliminado_en IS NULL
        """),
        {"sesion_id": sesion_id},
    )
    db.commit()
    return result.rowcount > 0


def get_alumnos_para_sesion(db: Session, sesion_id: int) -> list[AlumnoParaSesionRead]:
    rows = db.execute(text("""
        SELECT
            i.id                AS inscripcion_id,
            i.estudiante_id,
            e.nombre_completo,
            e.cedula_identidad,
            e.codigo_estudiante,
            da.id               AS detalle_id,
            da.estado_asistencia_id,
            ea.nombre           AS estado_asistencia,
            CASE WHEN da.id IS NOT NULL THEN TRUE ELSE FALSE END AS ya_tiene_detalle
        FROM sgetecba.inscripciones i
        JOIN sgetecba.estudiantes e
            ON e.id = i.estudiante_id
        JOIN sgetecba.sesiones_asistencia sa
            ON sa.oferta_asignatura_id = i.oferta_asignatura_id
           AND sa.eliminado_en IS NULL
        LEFT JOIN sgetecba.detalle_asistencia da
            ON da.sesion_asistencia_id = sa.id
           AND da.inscripcion_id = i.id
           AND da.eliminado_en IS NULL
        LEFT JOIN sgetecba.estados_asistencia ea
            ON ea.id = da.estado_asistencia_id
        WHERE sa.id = :sesion_id
          AND i.eliminado_en IS NULL
          AND i.activo = true
        ORDER BY e.nombre_completo
    """), {"sesion_id": sesion_id}).mappings().all()

    return [
        AlumnoParaSesionRead(
            inscripcion_id=int(r["inscripcion_id"]),
            estudiante_id=int(r["estudiante_id"]),
            nombre_completo=r["nombre_completo"],
            cedula_identidad=r.get("cedula_identidad"),
            codigo_estudiante=r.get("codigo_estudiante"),
            ya_tiene_detalle=bool(r["ya_tiene_detalle"]),
            estado_asistencia_id=r.get("estado_asistencia_id"),
            estado_asistencia=r.get("estado_asistencia"),
            detalle_id=r.get("detalle_id"),
        )
        for r in rows
    ]