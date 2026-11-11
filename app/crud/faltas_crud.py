from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.faltas import FaltaRead, FaltaJustificarUpdate

_SELECT_FALTA = """
    SELECT
        f.id,
        f.detalle_asistencia_id,
        f.estudiante_id,
        COALESCE(e.nombre_completo, '')     AS estudiante_nombre,
        e.cedula_identidad,
        f.inscripcion_id,
        f.fecha_falta,
        f.justificado,
        f.detalle_justificacion,
        f.observacion,
        f.creado_en,
        f.actualizado_en,
        sa.oferta_asignatura_id,
        COALESCE(asig.nombre, '')           AS asignatura_nombre
    FROM sgetecba.faltas f
    JOIN sgetecba.estudiantes e ON e.id = f.estudiante_id
    JOIN sgetecba.detalle_asistencia da ON da.id = f.detalle_asistencia_id
    JOIN sgetecba.sesiones_asistencia sa ON sa.id = da.sesion_asistencia_id
    JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
    JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
    WHERE f.eliminado_en IS NULL
"""


def _serialize(row: dict) -> FaltaRead:
    return FaltaRead(
        id=int(row["id"]),
        detalle_asistencia_id=int(row["detalle_asistencia_id"]),
        estudiante_id=int(row["estudiante_id"]),
        estudiante_nombre=row["estudiante_nombre"],
        cedula_identidad=row.get("cedula_identidad"),
        inscripcion_id=int(row["inscripcion_id"]),
        fecha_falta=row["fecha_falta"],
        justificado=bool(row["justificado"]),
        detalle_justificacion=row.get("detalle_justificacion"),
        observacion=row.get("observacion"),
        creado_en=row["creado_en"],
        actualizado_en=row["actualizado_en"],
        oferta_asignatura_id=int(row["oferta_asignatura_id"]),
        asignatura_nombre=row["asignatura_nombre"],
    )


def list_faltas(
    db: Session,
    inscripcion_id: int | None = None,
    estudiante_id: int | None = None,
) -> list[FaltaRead]:
    filters = ["f.eliminado_en IS NULL"]
    params: dict = {}

    if inscripcion_id is not None:
        filters.append("f.inscripcion_id = :inscripcion_id")
        params["inscripcion_id"] = inscripcion_id

    if estudiante_id is not None:
        filters.append("f.estudiante_id = :estudiante_id")
        params["estudiante_id"] = estudiante_id

    where_sql = " AND ".join(filters)

    rows = (
        db.execute(
            text(f"{_SELECT_FALTA} AND {where_sql} ORDER BY f.fecha_falta DESC"),
            params,
        )
        .mappings()
        .all()
    )
    return [_serialize(row) for row in rows]


def get_falta_by_id(db: Session, falta_id: int) -> FaltaRead | None:
    row = (
        db.execute(
            text(f"{_SELECT_FALTA} AND f.id = :falta_id LIMIT 1"),
            {"falta_id": falta_id},
        )
        .mappings()
        .first()
    )
    if not row:
        return None
    return _serialize(row)


def justificar_falta(
    db: Session, falta_id: int, data: FaltaJustificarUpdate, user_id: int
) -> FaltaRead | None:
    falta = db.execute(
        text("SELECT id FROM sgetecba.faltas WHERE id = :falta_id AND eliminado_en IS NULL LIMIT 1"),
        {"falta_id": falta_id},
    ).scalar_one_or_none()

    if not falta:
        return None

    db.execute(
        text("""
            UPDATE sgetecba.faltas
            SET justificado           = true,
                detalle_justificacion = :detalle_justificacion,
                observacion           = :observacion,
                registrado_por        = :user_id
            WHERE id = :falta_id AND eliminado_en IS NULL
        """),
        {
            "falta_id": falta_id,
            "detalle_justificacion": data.detalle_justificacion,
            "observacion": data.observacion,
            "user_id": user_id,
        },
    )
    db.commit()
    return get_falta_by_id(db=db, falta_id=falta_id)