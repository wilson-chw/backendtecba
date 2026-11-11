from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.asistencias import AsistenciaCreate, AsistenciaDetailRead, AsistenciaUpdate, EstadoAsistenciaRead

_SELECT_ASISTENCIA = """
    SELECT
        da.id,
        da.sesion_asistencia_id,
        sa.fecha_clase                          AS fecha,
        da.estudiante_id,
        COALESCE(e.nombre_completo, '')         AS estudiante_nombre,
        e.cedula_identidad,
        sa.oferta_asignatura_id,
        COALESCE(asig.nombre, '')               AS asignatura_nombre,
        da.estado_asistencia_id,
        ea.nombre                               AS estado_asistencia,
        da.observacion
    FROM sgetecba.detalle_asistencia da
    JOIN sgetecba.sesiones_asistencia sa ON sa.id = da.sesion_asistencia_id
                                        AND sa.eliminado_en IS NULL
    JOIN sgetecba.estudiantes e ON e.id = da.estudiante_id
    JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
    JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
    LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
    WHERE da.eliminado_en IS NULL
"""


def _serialize(row: dict) -> AsistenciaDetailRead:
    return AsistenciaDetailRead(
        id=int(row["id"]),
        sesion_asistencia_id=int(row["sesion_asistencia_id"]),
        fecha=row["fecha"],
        estudiante_id=int(row["estudiante_id"]),
        estudiante_nombre=row["estudiante_nombre"],
        cedula_identidad=row.get("cedula_identidad"),
        oferta_asignatura_id=int(row["oferta_asignatura_id"]),
        asignatura_nombre=row["asignatura_nombre"],
        estado_asistencia_id=row.get("estado_asistencia_id"),
        estado_asistencia=row.get("estado_asistencia"),
        observacion=row.get("observacion"),
    )


def get_asistencia_by_id(db: Session, asistencia_id: int) -> AsistenciaDetailRead | None:
    row = (
        db.execute(
            text(f"{_SELECT_ASISTENCIA} AND da.id = :asistencia_id LIMIT 1"),
            {"asistencia_id": asistencia_id},
        )
        .mappings()
        .first()
    )
    if not row:
        return None
    return _serialize(row)


def create_asistencia(db: Session, data: AsistenciaCreate) -> AsistenciaDetailRead:
    sesion = db.execute(
        text("""
            SELECT id, estado_sesion
            FROM sgetecba.sesiones_asistencia
            WHERE id = :sesion_asistencia_id
              AND eliminado_en IS NULL
            LIMIT 1
        """),
        {"sesion_asistencia_id": data.sesion_asistencia_id},
    ).mappings().first()

    if not sesion:
        raise ValueError("La sesión no existe o fue eliminada.")

    if sesion["estado_sesion"] in ("CERRADA", "CANCELADA"):
        raise ValueError(
            f"No se puede registrar asistencia: la sesión está en estado '{sesion['estado_sesion']}'."
        )

    inscripcion_id = db.execute(
        text("""
            SELECT i.id FROM sgetecba.inscripciones i
            JOIN sgetecba.sesiones_asistencia sa ON sa.oferta_asignatura_id = i.oferta_asignatura_id
            WHERE sa.id = :sesion_asistencia_id
              AND i.estudiante_id = :estudiante_id
              AND i.eliminado_en IS NULL
              AND i.activo = true
              AND sa.eliminado_en IS NULL
            LIMIT 1
        """),
        {"sesion_asistencia_id": data.sesion_asistencia_id, "estudiante_id": data.estudiante_id},
    ).scalar_one_or_none()

    if not inscripcion_id:
        raise ValueError(
            f"No existe inscripción activa para el estudiante {data.estudiante_id} en esa sesión."
        )

    result = db.execute(
        text("""
            INSERT INTO sgetecba.detalle_asistencia
                (sesion_asistencia_id, inscripcion_id, estudiante_id,
                 estado_asistencia_id, observacion)
            VALUES
                (:sesion_asistencia_id, :inscripcion_id, :estudiante_id,
                 :estado_asistencia_id, :observacion)
            RETURNING id
        """),
        {
            "sesion_asistencia_id": data.sesion_asistencia_id,
            "inscripcion_id": inscripcion_id,
            "estudiante_id": data.estudiante_id,
            "estado_asistencia_id": data.estado_asistencia_id,
            "observacion": data.observacion,
        },
    )
    db.commit()
    new_id = result.scalar_one()
    return get_asistencia_by_id(db=db, asistencia_id=new_id)


def update_asistencia(db: Session, asistencia_id: int, data: AsistenciaUpdate) -> AsistenciaDetailRead | None:
    fields = data.model_dump(exclude_unset=True)
    if not fields:
        return get_asistencia_by_id(db=db, asistencia_id=asistencia_id)
    set_clauses = ", ".join(f"{col} = :{col}" for col in fields)
    fields["asistencia_id"] = asistencia_id
    db.execute(
        text(f"""
            UPDATE sgetecba.detalle_asistencia
            SET {set_clauses}, actualizado_en = now()
            WHERE id = :asistencia_id AND eliminado_en IS NULL
        """),
        fields,
    )
    db.commit()
    return get_asistencia_by_id(db=db, asistencia_id=asistencia_id)


def delete_asistencia(db: Session, asistencia_id: int) -> bool:
    result = db.execute(
        text("""
            UPDATE sgetecba.detalle_asistencia
            SET eliminado_en = now(), actualizado_en = now()
            WHERE id = :asistencia_id AND eliminado_en IS NULL
        """),
        {"asistencia_id": asistencia_id},
    )
    db.commit()
    return result.rowcount > 0


def list_estados_asistencia(db: Session) -> list[EstadoAsistenciaRead]:
    rows = (
        db.execute(
            text("""
                SELECT id, nombre
                FROM sgetecba.estados_asistencia
                WHERE activo = true
                ORDER BY id
            """)
        )
        .mappings()
        .all()
    )
    return [EstadoAsistenciaRead(id=row["id"], nombre=row["nombre"]) for row in rows]