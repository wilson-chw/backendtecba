from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.abandonos import AbandonoCreate, AbandonoRead, MotivoAbandonoRead

_SELECT_ABANDONO = """
    SELECT
        ae.id,
        ae.estudiante_id,
        COALESCE(e.nombre_completo, '')     AS estudiante_nombre,
        e.cedula_identidad,
        ae.inscripcion_id,
        ae.motivo_abandono_id,
        ma.nombre                           AS motivo_abandono_nombre,
        ae.fecha_abandono,
        ae.observacion,
        ae.tipo_abandono,
        ae.activo,
        ae.creado_en
    FROM sgetecba.abandonos_estudiantes ae
    JOIN sgetecba.estudiantes e ON e.id = ae.estudiante_id
    LEFT JOIN sgetecba.motivos_abandono ma ON ma.id = ae.motivo_abandono_id
    WHERE ae.eliminado_en IS NULL
"""


def _serialize(row: dict) -> AbandonoRead:
    return AbandonoRead(
        id=int(row["id"]),
        estudiante_id=int(row["estudiante_id"]),
        estudiante_nombre=row["estudiante_nombre"],
        cedula_identidad=row.get("cedula_identidad"),
        inscripcion_id=int(row["inscripcion_id"]) if row.get("inscripcion_id") else None,
        motivo_abandono_id=int(row["motivo_abandono_id"]) if row.get("motivo_abandono_id") else None,
        motivo_abandono_nombre=row.get("motivo_abandono_nombre"),
        fecha_abandono=row["fecha_abandono"],
        observacion=row.get("observacion"),
        tipo_abandono=row["tipo_abandono"],
        activo=bool(row["activo"]),
        creado_en=row["creado_en"],
    )


def list_abandonos(
    db: Session,
    estudiante_id: int | None = None,
    oferta_id: int | None = None,
) -> list[AbandonoRead]:
    filters = ["ae.eliminado_en IS NULL"]
    params: dict = {}

    if estudiante_id is not None:
        filters.append("ae.estudiante_id = :estudiante_id")
        params["estudiante_id"] = estudiante_id

    if oferta_id is not None:
        filters.append("ae.inscripcion_id IN (SELECT id FROM sgetecba.inscripciones WHERE oferta_asignatura_id = :oferta_id AND eliminado_en IS NULL)")
        params["oferta_id"] = oferta_id

    where_sql = " AND ".join(filters)

    rows = (
        db.execute(
            text(f"{_SELECT_ABANDONO} AND {where_sql} ORDER BY ae.fecha_abandono DESC"),
            params,
        )
        .mappings()
        .all()
    )
    return [_serialize(row) for row in rows]


def get_abandono_by_id(db: Session, abandono_id: int) -> AbandonoRead | None:
    row = (
        db.execute(
            text(f"{_SELECT_ABANDONO} AND ae.id = :abandono_id LIMIT 1"),
            {"abandono_id": abandono_id},
        )
        .mappings()
        .first()
    )
    if not row:
        return None
    return _serialize(row)


def create_abandono(db: Session, data: AbandonoCreate, user_id: int) -> AbandonoRead:
    if data.inscripcion_id:
        inscripcion = db.execute(
            text("""
                SELECT id FROM sgetecba.inscripciones
                WHERE id = :inscripcion_id
                  AND estudiante_id = :estudiante_id
                  AND eliminado_en IS NULL
                LIMIT 1
            """),
            {"inscripcion_id": data.inscripcion_id, "estudiante_id": data.estudiante_id},
        ).scalar_one_or_none()
        if not inscripcion:
            raise ValueError("La inscripción no existe o no pertenece al estudiante.")

        ya_existe = db.execute(
            text("""
                SELECT id FROM sgetecba.abandonos_estudiantes
                WHERE inscripcion_id = :inscripcion_id
                  AND tipo_abandono = 'MATERIA'
                  AND eliminado_en IS NULL
                LIMIT 1
            """),
            {"inscripcion_id": data.inscripcion_id},
        ).scalar_one_or_none()
        if ya_existe:
            raise ValueError("Ya existe un abandono registrado para esa inscripción.")

    result = db.execute(
        text("""
            INSERT INTO sgetecba.abandonos_estudiantes
                (estudiante_id, inscripcion_id, motivo_abandono_id,
                 fecha_abandono, observacion, tipo_abandono, registrado_por)
            VALUES
                (:estudiante_id, :inscripcion_id, :motivo_abandono_id,
                 :fecha_abandono, :observacion, :tipo_abandono, :user_id)
            RETURNING id
        """),
        {
            "estudiante_id": data.estudiante_id,
            "inscripcion_id": data.inscripcion_id,
            "motivo_abandono_id": data.motivo_abandono_id,
            "fecha_abandono": data.fecha_abandono,
            "observacion": data.observacion,
            "tipo_abandono": data.tipo_abandono,
            "user_id": user_id,
        },
    )

    abandono_id = result.scalar_one()

    if data.inscripcion_id:
        db.execute(
            text("""
                UPDATE sgetecba.inscripciones
                SET activo = false, fecha_baja = :fecha_abandono
                WHERE id = :inscripcion_id AND eliminado_en IS NULL
            """),
            {"inscripcion_id": data.inscripcion_id, "fecha_abandono": data.fecha_abandono},
        )

    db.commit()
    return get_abandono_by_id(db=db, abandono_id=abandono_id)


def list_motivos_abandono(db: Session) -> list[MotivoAbandonoRead]:
    rows = (
        db.execute(
            text("SELECT id, codigo, nombre, descripcion FROM sgetecba.motivos_abandono WHERE activo = true ORDER BY id")
        )
        .mappings()
        .all()
    )
    return [MotivoAbandonoRead(id=row["id"], codigo=row["codigo"], nombre=row["nombre"], descripcion=row.get("descripcion")) for row in rows]