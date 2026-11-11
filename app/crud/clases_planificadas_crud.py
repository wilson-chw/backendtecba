# C:\work mio\sgetecba\backend\app\crud\clases_planificadas_crud.py

from typing import Optional
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.clases_planificadas import (
    ClasePlanificadaCreate,
    ClasePlanificadaEstadoUpdate,
    ClasePlanificadaRead,
    HorarioClaseAdminCreate,
    HorarioClaseAdminUpdate,
    HorarioClaseAdminRead,
    HorarioSlotSimple,
    OfertaConHorarios,
)

_SELECT_CLASE = """
    SELECT
        cp.id,
        cp.oferta_asignatura_id,
        cp.asignacion_docente_id,
        cp.fecha_planificada,
        cp.hora_inicio,
        cp.hora_fin,
        cp.estado,
        cp.observacion,
        cp.activo,
        a.nombre    AS asignatura_nombre,
        c.nombre    AS carrera_nombre,
        d.nombres || ' ' || d.apellidos AS docente_nombre
    FROM sgetecba.clases_planificadas cp
    JOIN sgetecba.ofertas_asignaturas oa ON oa.id = cp.oferta_asignatura_id
    JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
    JOIN sgetecba.carreras c ON c.id = oa.carrera_id
    LEFT JOIN sgetecba.asignaciones_docente ad ON ad.id = cp.asignacion_docente_id
    LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
    WHERE cp.eliminado_en IS NULL
"""

_SELECT_HORARIO = """
    SELECT
        hc.id,
        hc.oferta_asignatura_id,
        hc.asignacion_docente_id,
        hc.dia_semana,
        hc.hora_inicio,
        hc.hora_fin,
        hc.activo,
        a.nombre    AS asignatura_nombre,
        c.nombre    AS carrera_nombre,
        d.nombres || ' ' || d.apellidos AS docente_nombre
    FROM sgetecba.horario_clases hc
    JOIN sgetecba.ofertas_asignaturas oa ON oa.id = hc.oferta_asignatura_id
    JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
    JOIN sgetecba.carreras c ON c.id = oa.carrera_id
    LEFT JOIN sgetecba.asignaciones_docente ad ON ad.id = hc.asignacion_docente_id
    LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
    WHERE hc.eliminado_en IS NULL
"""


def _row_to_clase(r) -> ClasePlanificadaRead:
    return ClasePlanificadaRead(
        id=r["id"],
        oferta_asignatura_id=r["oferta_asignatura_id"],
        asignacion_docente_id=r["asignacion_docente_id"],
        fecha_planificada=r["fecha_planificada"],
        hora_inicio=r["hora_inicio"],
        hora_fin=r["hora_fin"],
        estado=r["estado"],
        observacion=r["observacion"],
        activo=r["activo"],
        asignatura_nombre=r["asignatura_nombre"],
        carrera_nombre=r["carrera_nombre"],
        docente_nombre=r["docente_nombre"],
    )


def _row_to_horario(r) -> HorarioClaseAdminRead:
    return HorarioClaseAdminRead(
        id=r["id"],
        oferta_asignatura_id=r["oferta_asignatura_id"],
        asignacion_docente_id=r["asignacion_docente_id"],
        dia_semana=r["dia_semana"],
        hora_inicio=r["hora_inicio"],
        hora_fin=r["hora_fin"],
        activo=r["activo"],
        asignatura_nombre=r["asignatura_nombre"],
        carrera_nombre=r["carrera_nombre"],
        docente_nombre=r["docente_nombre"],
    )


def listar_clases(
    db: Session,
    oferta_asignatura_id: Optional[int],
    docente_id: Optional[int],
    fecha_desde: Optional[str],
    fecha_hasta: Optional[str],
) -> list[ClasePlanificadaRead]:
    filtros = ""
    params: dict = {}

    if oferta_asignatura_id:
        filtros += " AND cp.oferta_asignatura_id = :oferta_id"
        params["oferta_id"] = oferta_asignatura_id

    if docente_id:
        filtros += " AND ad.docente_id = :docente_id"
        params["docente_id"] = docente_id

    if fecha_desde:
        filtros += " AND cp.fecha_planificada >= :fecha_desde"
        params["fecha_desde"] = fecha_desde

    if fecha_hasta:
        filtros += " AND cp.fecha_planificada <= :fecha_hasta"
        params["fecha_hasta"] = fecha_hasta

    rows = db.execute(
        text(_SELECT_CLASE + filtros + " ORDER BY cp.fecha_planificada, cp.hora_inicio"),
        params,
    ).mappings().all()

    return [_row_to_clase(r) for r in rows]


def obtener_clase(db: Session, clase_id: int) -> Optional[ClasePlanificadaRead]:
    row = db.execute(
        text(_SELECT_CLASE + " AND cp.id = :id"),
        {"id": clase_id},
    ).mappings().first()
    return _row_to_clase(row) if row else None


def crear_clase(db: Session, payload: ClasePlanificadaCreate) -> ClasePlanificadaRead:
    existe_oferta = db.execute(
        text("SELECT 1 FROM sgetecba.ofertas_asignaturas WHERE id = :id AND eliminado_en IS NULL"),
        {"id": payload.oferta_asignatura_id},
    ).first()
    if not existe_oferta:
        raise ValueError("La oferta de asignatura no existe o fue eliminada.")

    if payload.asignacion_docente_id:
        asig_correcta = db.execute(
            text("""
                SELECT 1 FROM sgetecba.asignaciones_docente
                WHERE id = :aid AND oferta_asignatura_id = :oid
                  AND activo = true AND eliminado_en IS NULL
            """),
            {"aid": payload.asignacion_docente_id, "oid": payload.oferta_asignatura_id},
        ).first()
        if not asig_correcta:
            raise ValueError("La asignación docente no existe o no corresponde a la oferta indicada.")

    row = db.execute(
        text("""
            INSERT INTO sgetecba.clases_planificadas
                (oferta_asignatura_id, asignacion_docente_id, fecha_planificada,
                 hora_inicio, hora_fin, estado, observacion, activo)
            VALUES
                (:oid, :aid, :fecha, :hi, :hf, 'PROGRAMADA', :obs, true)
            RETURNING id
        """),
        {
            "oid": payload.oferta_asignatura_id,
            "aid": payload.asignacion_docente_id,
            "fecha": payload.fecha_planificada,
            "hi": payload.hora_inicio,
            "hf": payload.hora_fin,
            "obs": payload.observacion,
        },
    ).first()

    db.commit()
    return obtener_clase(db, row[0])


def cambiar_estado_clase(
    db: Session, clase_id: int, payload: ClasePlanificadaEstadoUpdate
) -> Optional[ClasePlanificadaRead]:
    existe = db.execute(
        text("SELECT id FROM sgetecba.clases_planificadas WHERE id = :id AND eliminado_en IS NULL"),
        {"id": clase_id},
    ).first()
    if not existe:
        return None

    sets = "estado = :estado"
    params: dict = {"estado": payload.estado, "id": clase_id}

    if payload.observacion is not None:
        sets += ", observacion = :obs"
        params["obs"] = payload.observacion

    db.execute(
        text(f"UPDATE sgetecba.clases_planificadas SET {sets} WHERE id = :id"),
        params,
    )
    db.commit()
    return obtener_clase(db, clase_id)


def eliminar_clase(db: Session, clase_id: int) -> bool:
    tiene_sesion = db.execute(
        text("""
            SELECT 1 FROM sgetecba.sesiones_asistencia
            WHERE clase_planificada_id = :id AND eliminado_en IS NULL
            LIMIT 1
        """),
        {"id": clase_id},
    ).first()
    if tiene_sesion:
        raise ValueError("No se puede eliminar: la clase ya tiene una sesión de asistencia asociada.")

    result = db.execute(
        text("""
            UPDATE sgetecba.clases_planificadas
            SET eliminado_en = now(), activo = false
            WHERE id = :id AND eliminado_en IS NULL
        """),
        {"id": clase_id},
    )
    db.commit()
    return result.rowcount > 0


def listar_horarios_admin(
    db: Session,
    oferta_asignatura_id: Optional[int],
    docente_id: Optional[int],
) -> list[HorarioClaseAdminRead]:
    filtros = ""
    params: dict = {}

    if oferta_asignatura_id:
        filtros += " AND hc.oferta_asignatura_id = :oferta_id"
        params["oferta_id"] = oferta_asignatura_id

    if docente_id:
        filtros += " AND ad.docente_id = :docente_id"
        params["docente_id"] = docente_id

    rows = db.execute(
        text(_SELECT_HORARIO + filtros + " ORDER BY hc.dia_semana, hc.hora_inicio"),
        params,
    ).mappings().all()

    return [_row_to_horario(r) for r in rows]


def obtener_horario_admin(db: Session, horario_id: int) -> Optional[HorarioClaseAdminRead]:
    row = db.execute(
        text(_SELECT_HORARIO + " AND hc.id = :id"),
        {"id": horario_id},
    ).mappings().first()
    return _row_to_horario(row) if row else None


def crear_horario_admin(db: Session, payload: HorarioClaseAdminCreate) -> HorarioClaseAdminRead:
    existe_oferta = db.execute(
        text("SELECT 1 FROM sgetecba.ofertas_asignaturas WHERE id = :id AND eliminado_en IS NULL"),
        {"id": payload.oferta_asignatura_id},
    ).first()
    if not existe_oferta:
        raise ValueError("La oferta de asignatura no existe o fue eliminada.")

    asignacion_docente_id = payload.asignacion_docente_id
    if payload.sin_docente:
        # El horario se define antes de confirmar docentes: queda explícitamente sin asignación.
        asignacion_docente_id = None
    elif asignacion_docente_id:
        asig_correcta = db.execute(
            text("""
                SELECT 1 FROM sgetecba.asignaciones_docente
                WHERE id = :aid AND oferta_asignatura_id = :oid
                  AND activo = true AND eliminado_en IS NULL
            """),
            {"aid": asignacion_docente_id, "oid": payload.oferta_asignatura_id},
        ).first()
        if not asig_correcta:
            raise ValueError("La asignación docente no existe o no corresponde a la oferta indicada.")
    else:
        # Auto-resolve: si la oferta tiene un docente asignado, vincular el horario
        row_asig = db.execute(
            text("""
                SELECT id FROM sgetecba.asignaciones_docente
                WHERE oferta_asignatura_id = :oid
                  AND activo = true AND eliminado_en IS NULL
                LIMIT 1
            """),
            {"oid": payload.oferta_asignatura_id},
        ).first()
        if row_asig:
            asignacion_docente_id = row_asig[0]

    existe_horario = db.execute(
        text("""
            SELECT 1 FROM sgetecba.horario_clases
            WHERE oferta_asignatura_id = :oid
              AND dia_semana = :dia
              AND hora_inicio = :hi
              AND eliminado_en IS NULL
            LIMIT 1
        """),
        {
            "oid": payload.oferta_asignatura_id,
            "dia": payload.dia_semana,
            "hi": payload.hora_inicio,
        },
    ).first()
    if existe_horario:
        raise ValueError("Ya existe un horario para esta materia en ese día y bloque horario.")

    if asignacion_docente_id:
        docente_id = db.execute(
            text("SELECT docente_id FROM sgetecba.asignaciones_docente WHERE id = :id"),
            {"id": asignacion_docente_id},
        ).scalar()
        if docente_id:
            conflicto_docente = db.execute(
                text("""
                    SELECT 1
                    FROM sgetecba.horario_clases h
                    JOIN sgetecba.asignaciones_docente ad ON ad.id = h.asignacion_docente_id
                    WHERE ad.docente_id = :docente_id
                      AND h.dia_semana = :dia
                      AND h.eliminado_en IS NULL AND h.activo
                      AND ad.eliminado_en IS NULL AND ad.activo
                      AND h.oferta_asignatura_id <> :oid
                      AND h.hora_inicio < :hf
                      AND :hi < h.hora_fin
                    LIMIT 1
                """),
                {
                    "docente_id": docente_id,
                    "dia": payload.dia_semana,
                    "oid": payload.oferta_asignatura_id,
                    "hi": payload.hora_inicio,
                    "hf": payload.hora_fin,
                },
            ).first()
            if conflicto_docente:
                raise ValueError("El docente ya tiene otra clase en ese día y horario.")

    conflicto_materia = db.execute(
        text("""
            SELECT 1
            FROM sgetecba.horario_clases
            WHERE oferta_asignatura_id = :oid
              AND dia_semana = :dia
              AND eliminado_en IS NULL AND activo
              AND hora_inicio < :hf
              AND :hi < hora_fin
            LIMIT 1
        """),
        {
            "oid": payload.oferta_asignatura_id,
            "dia": payload.dia_semana,
            "hi": payload.hora_inicio,
            "hf": payload.hora_fin,
        },
    ).first()
    if conflicto_materia:
        raise ValueError("La materia ya tiene un horario que se superpone en ese día.")

    row = db.execute(
        text("""
            INSERT INTO sgetecba.horario_clases
                (oferta_asignatura_id, asignacion_docente_id, dia_semana, hora_inicio, hora_fin, activo)
            VALUES
                (:oid, :aid, :dia, :hi, :hf, true)
            RETURNING id
        """),
        {
            "oid": payload.oferta_asignatura_id,
            "aid": asignacion_docente_id,
            "dia": payload.dia_semana,
            "hi": payload.hora_inicio,
            "hf": payload.hora_fin,
        },
    ).first()

    db.commit()
    return obtener_horario_admin(db, row[0])


def actualizar_horario_admin(
    db: Session, horario_id: int, payload: HorarioClaseAdminUpdate
) -> Optional[HorarioClaseAdminRead]:
    existe = db.execute(
        text("""
            SELECT oferta_asignatura_id, dia_semana, hora_inicio, hora_fin
            FROM sgetecba.horario_clases
            WHERE id = :id AND eliminado_en IS NULL
        """),
        {"id": horario_id},
    ).mappings().first()
    if not existe:
        return None

    sets = []
    params: dict = {"id": horario_id}
    docente_id: int | None = None

    if payload.dia_semana is not None:
        sets.append("dia_semana = :dia")
        params["dia"] = payload.dia_semana

    if payload.hora_inicio is not None:
        sets.append("hora_inicio = :hi")
        params["hi"] = payload.hora_inicio

    if payload.hora_fin is not None:
        sets.append("hora_fin = :hf")
        params["hf"] = payload.hora_fin

    if payload.activo is not None:
        sets.append("activo = :activo")
        params["activo"] = payload.activo

    if payload.asignacion_docente_id is not None:
        asignacion = db.execute(
            text("""
                SELECT ad.id, ad.docente_id
                FROM sgetecba.asignaciones_docente ad
                WHERE ad.id = :aid
                  AND ad.oferta_asignatura_id = :oid
                  AND ad.activo = true AND ad.eliminado_en IS NULL
            """),
            {
                "aid": payload.asignacion_docente_id,
                "oid": existe["oferta_asignatura_id"],
            },
        ).mappings().first()
        if not asignacion:
            raise ValueError("La asignación docente no existe o no corresponde a la oferta indicada.")
        docente_id = int(asignacion["docente_id"])
        sets.append("asignacion_docente_id = :aid")
        params["aid"] = payload.asignacion_docente_id

    if not sets:
        return obtener_horario_admin(db, horario_id)

    dia_final = payload.dia_semana if payload.dia_semana is not None else int(existe["dia_semana"])
    hi_final = payload.hora_inicio if payload.hora_inicio is not None else existe["hora_inicio"]
    hf_final = payload.hora_fin if payload.hora_fin is not None else existe["hora_fin"]
    if hf_final <= hi_final:
        raise ValueError("hora_fin debe ser mayor a hora_inicio.")

    if docente_id is not None:
        conflicto_docente = db.execute(
            text("""
                SELECT 1
                FROM sgetecba.horario_clases h
                JOIN sgetecba.asignaciones_docente ad ON ad.id = h.asignacion_docente_id
                WHERE ad.docente_id = :docente_id
                  AND h.dia_semana = :dia
                  AND h.id <> :horario_id
                  AND h.eliminado_en IS NULL AND h.activo
                  AND ad.eliminado_en IS NULL AND ad.activo
                  AND h.hora_inicio < :hf
                  AND :hi < h.hora_fin
                LIMIT 1
            """),
            {
                "docente_id": docente_id,
                "dia": dia_final,
                "horario_id": horario_id,
                "hi": hi_final,
                "hf": hf_final,
            },
        ).first()
        if conflicto_docente:
            raise ValueError("El docente ya tiene otra clase en ese día y horario.")

    db.execute(
        text(f"UPDATE sgetecba.horario_clases SET {', '.join(sets)} WHERE id = :id"),
        params,
    )
    db.commit()
    return obtener_horario_admin(db, horario_id)


def eliminar_horario_admin(db: Session, horario_id: int) -> bool:
    result = db.execute(
        text("""
            UPDATE sgetecba.horario_clases
            SET eliminado_en = now(), activo = false
            WHERE id = :id AND eliminado_en IS NULL
        """),
        {"id": horario_id},
    )
    db.commit()
    return result.rowcount > 0


def listar_ofertas_con_horarios(
    db: Session,
    periodo_academico_id: int,
    carrera_id: Optional[int] = None,
    turno_id: Optional[int] = None,
) -> list[OfertaConHorarios]:
    filtros = ""
    params: dict = {"periodo_id": periodo_academico_id}

    if carrera_id is not None:
        filtros += " AND oa.carrera_id = :carrera_id"
        params["carrera_id"] = carrera_id
    if turno_id is not None:
        filtros += " AND oa.turno_id = :turno_id"
        params["turno_id"] = turno_id

    rows = db.execute(text("""
        SELECT
            oa.id                           AS oferta_id,
            a.nombre                        AS asignatura_nombre,
            c.nombre                        AS carrera_nombre,
            na.nombre                       AS nivel_nombre,
            t.nombre                        AS turno_nombre,
            g.nombre                        AS grupo_nombre,
            d.nombres || ' ' || d.apellidos AS docente_nombre,
            ad.id                           AS asignacion_docente_id,
            d.id                            AS docente_id,
            hc.id                           AS horario_id,
            hc.dia_semana,
            CAST(hc.hora_inicio AS TEXT)    AS hora_inicio,
            CAST(hc.hora_fin    AS TEXT)    AS hora_fin
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
        LEFT JOIN sgetecba.asignaciones_docente ad
            ON ad.oferta_asignatura_id = oa.id
            AND ad.activo = true AND ad.eliminado_en IS NULL
        LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
        LEFT JOIN sgetecba.horario_clases hc
            ON hc.oferta_asignatura_id = oa.id
            AND hc.activo = true AND hc.eliminado_en IS NULL
        WHERE oa.periodo_academico_id = :periodo_id
          AND oa.eliminado_en IS NULL
    """ + filtros + """
        ORDER BY na.id NULLS LAST, a.nombre, c.nombre NULLS LAST,
                 hc.dia_semana NULLS LAST, hc.hora_inicio NULLS LAST
    """), params).mappings().all()

    ofertas: dict[int, OfertaConHorarios] = {}
    for r in rows:
        oid = int(r["oferta_id"])
        if oid not in ofertas:
            ofertas[oid] = OfertaConHorarios(
                oferta_id=oid,
                asignatura_nombre=r["asignatura_nombre"] or "",
                carrera_nombre=r["carrera_nombre"],
                nivel_nombre=r["nivel_nombre"],
                turno_nombre=r["turno_nombre"],
                grupo_nombre=r["grupo_nombre"],
                docente_id=r["docente_id"],
                docente_nombre=r["docente_nombre"],
                asignacion_docente_id=r["asignacion_docente_id"],
                horarios=[],
            )
        if r["horario_id"] is not None:
            ofertas[oid].horarios.append(
                HorarioSlotSimple(
                    id=int(r["horario_id"]),
                    dia_semana=int(r["dia_semana"]),
                    hora_inicio=str(r["hora_inicio"])[:5],
                    hora_fin=str(r["hora_fin"])[:5],
                )
            )
    return list(ofertas.values())