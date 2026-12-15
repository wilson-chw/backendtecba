from datetime import date
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.schemas.sesiones import (
    AlumnoParaSesionRead,
    ConfirmarAsistenciaAsistentePayload,
    GuardarAsistenciaDocentePayload,
    LicenciaCreate,
    LicenciaRead,
    LicenciaUpdate,
    SesionCreate,
    SesionRead,
    SesionUpdate,
)
from app.services.licencias_service import estado_retorno_por_defecto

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
        c.id AS carrera_id,
        c.nombre AS carrera_nombre,
        pa.id AS periodo_academico_id,
        pa.nombre AS periodo_nombre,
        g.codigo AS grupo_codigo,
        t.nombre AS turno_nombre,
        TRIM(CONCAT(d.nombres, ' ', d.apellidos)) AS docente_nombre,
        COALESCE(sa.docente_asistio, true) AS docente_asistio,
        sa.verificado_por,
        u_verif.nombre_completo AS verificado_por_nombre,
        sa.verificado_en,
        COALESCE(sa.conteo_presentes, 0) AS conteo_presentes,
        COALESCE(sa.conteo_faltas, 0) AS conteo_faltas,
        COALESCE(sa.conteo_retrasos, 0) AS conteo_retrasos,
        COALESCE(sa.conteo_licencias, 0) AS conteo_licencias,
        sa.creado_por,
        u_crea.nombre_completo AS creado_por_nombre,
        sa.creado_en,
        sa.actualizado_en
    FROM sgetecba.sesiones_asistencia sa
    JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
    JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
    JOIN sgetecba.carreras c ON c.id = oa.carrera_id
    JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
    LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
    LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
    LEFT JOIN sgetecba.asignaciones_docente ad 
        ON (ad.id = sa.asignacion_docente_id OR (sa.asignacion_docente_id IS NULL AND ad.oferta_asignatura_id = oa.id AND ad.activo = true AND ad.eliminado_en IS NULL))
    LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
    LEFT JOIN sgetecba.usuarios u_crea ON u_crea.id = sa.creado_por
    LEFT JOIN sgetecba.usuarios u_verif ON u_verif.id = sa.verificado_por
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
        carrera_id=row.get("carrera_id"),
        carrera_nombre=row.get("carrera_nombre"),
        periodo_academico_id=row.get("periodo_academico_id"),
        periodo_nombre=row.get("periodo_nombre"),
        grupo_codigo=row.get("grupo_codigo"),
        turno_nombre=row.get("turno_nombre"),
        docente_nombre=row.get("docente_nombre"),
        docente_asistio=bool(row.get("docente_asistio", True)),
        verificado_por=row.get("verificado_por"),
        verificado_por_nombre=row.get("verificado_por_nombre"),
        verificado_en=row.get("verificado_en"),
        conteo_presentes=int(row.get("conteo_presentes") or 0),
        conteo_faltas=int(row.get("conteo_faltas") or 0),
        conteo_retrasos=int(row.get("conteo_retrasos") or 0),
        conteo_licencias=int(row.get("conteo_licencias") or 0),
        creado_por=row.get("creado_por"),
        creado_por_nombre=row.get("creado_por_nombre"),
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
        text(f"{_SELECT_SESION}{extra} ORDER BY sa.fecha_clase DESC, sa.id DESC"),
        params,
    ).mappings().all()
    return [_serialize(r) for r in rows]


def get_sesion_by_id(db: Session, sesion_id: int) -> SesionRead | None:
    row = db.execute(
        text(f"{_SELECT_SESION} AND sa.id = :sesion_id LIMIT 1"),
        {"sesion_id": sesion_id},
    ).mappings().first()
    return _serialize(row) if row else None


def obtener_o_crear_sesion_hoy(db: Session, oferta_asignatura_id: int, user_id: int | None = None) -> SesionRead:
    """Busca la sesión de hoy para la oferta. Si no existe, la inicializa en estado ABIERTA."""
    row = db.execute(
        text(f"{_SELECT_SESION} AND sa.oferta_asignatura_id = :oferta_id AND sa.fecha_clase = CURRENT_DATE LIMIT 1"),
        {"oferta_id": oferta_asignatura_id},
    ).mappings().first()

    if row:
        return _serialize(row)

    # Crear nueva sesión para hoy
    res = db.execute(
        text("""
            INSERT INTO sgetecba.sesiones_asistencia
                (oferta_asignatura_id, fecha_clase, estado_sesion, hora_inicio, creado_por, docente_asistio)
            VALUES
                (:oferta_id, CURRENT_DATE, 'ABIERTA', CURRENT_TIME, :user_id, true)
            RETURNING id
        """),
        {"oferta_id": oferta_asignatura_id, "user_id": user_id},
    )
    db.commit()
    return get_sesion_by_id(db=db, sesion_id=res.scalar_one())


def create_sesion(db: Session, data: SesionCreate, user_id: int | None = None) -> SesionRead:
    result = db.execute(
        text("""
            INSERT INTO sgetecba.sesiones_asistencia
                (oferta_asignatura_id, asignacion_docente_id, fecha_clase,
                 estado_sesion, hora_inicio, hora_fin, observacion_general, creado_por, docente_asistio)
            VALUES
                (:oferta_asignatura_id, :asignacion_docente_id, :fecha_clase,
                 :estado_sesion, :hora_inicio, :hora_fin, :observacion_general, :user_id, true)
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
            "user_id": user_id,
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
    """Retorna los alumnos inscritos para pasar lista, detectando licencias activas y rectificaciones."""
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
            da.observacion,
            CASE WHEN da.id IS NOT NULL THEN TRUE ELSE FALSE END AS ya_tiene_detalle,
            CASE WHEN lic.id IS NOT NULL THEN TRUE ELSE FALSE END AS tiene_licencia,
            lic.motivo          AS licencia_motivo,
            COALESCE(da.modificado_por_asistente, false) AS modificado_por_asistente,
            da.estado_original_docente_id,
            ea_orig.nombre      AS estado_original_docente,
            ee.codigo           AS estado_estudiante_codigo,
            ee.nombre           AS estado_estudiante_nombre
        FROM sgetecba.inscripciones i
        JOIN sgetecba.estudiantes e
            ON e.id = i.estudiante_id
        LEFT JOIN sgetecba.estados_estudiante ee
            ON ee.id = e.estado_estudiante_id
        JOIN sgetecba.sesiones_asistencia sa
            ON sa.oferta_asignatura_id = i.oferta_asignatura_id
           AND sa.eliminado_en IS NULL
        LEFT JOIN sgetecba.detalle_asistencia da
            ON da.sesion_asistencia_id = sa.id
           AND da.inscripcion_id = i.id
           AND da.eliminado_en IS NULL
        LEFT JOIN sgetecba.estados_asistencia ea
            ON ea.id = da.estado_asistencia_id
        LEFT JOIN sgetecba.estados_asistencia ea_orig
            ON ea_orig.id = da.estado_original_docente_id
        LEFT JOIN sgetecba.licencias_estudiantes lic
            ON lic.estudiante_id = i.estudiante_id
           AND sa.fecha_clase >= lic.fecha_inicio
           AND sa.fecha_clase <= lic.fecha_fin
           AND lic.activo = true
           AND lic.eliminado_en IS NULL
        WHERE sa.id = :sesion_id
          AND i.eliminado_en IS NULL
          AND i.activo = true
        ORDER BY e.nombre_completo
    """), {"sesion_id": sesion_id}).mappings().all()

    alumnos: list[AlumnoParaSesionRead] = []
    for r in rows:
        tiene_lic = bool(r["tiene_licencia"])
        # Si tiene licencia oficial y no tiene detalle registrado, sugerir estado 4 (JUSTIFICADO)
        estado_id = r["estado_asistencia_id"]
        estado_nom = r["estado_asistencia"]
        if tiene_lic and estado_id is None:
            estado_id = 4
            estado_nom = "Ausente Justificado"

        alumnos.append(
            AlumnoParaSesionRead(
                inscripcion_id=int(r["inscripcion_id"]),
                estudiante_id=int(r["estudiante_id"]),
                nombre_completo=r["nombre_completo"],
                cedula_identidad=r.get("cedula_identidad"),
                codigo_estudiante=r.get("codigo_estudiante"),
                ya_tiene_detalle=bool(r["ya_tiene_detalle"]),
                estado_asistencia_id=estado_id,
                estado_asistencia=estado_nom,
                detalle_id=r.get("detalle_id"),
                tiene_licencia=tiene_lic,
                licencia_motivo=r.get("licencia_motivo"),
                observacion=r.get("observacion"),
                estado_estudiante_codigo=r.get("estado_estudiante_codigo"),
                estado_estudiante_nombre=r.get("estado_estudiante_nombre"),
                modificado_por_asistente=bool(r.get("modificado_por_asistente")),
                estado_original_docente_id=r.get("estado_original_docente_id"),
                estado_original_docente=r.get("estado_original_docente"),
            )
        )
    return alumnos


def guardar_asistencia_docente(
    db: Session,
    sesion_id: int,
    payload: GuardarAsistenciaDocentePayload,
    user_id: int,
) -> SesionRead:
    """Registra la lista rápida tomada por el docente con estados 1: Presente o 2: Falta (o 4: Licencia)."""
    # 1. Upsert en detalle_asistencia para cada alumno
    for item in payload.items:
        db.execute(
            text("""
                INSERT INTO sgetecba.detalle_asistencia
                    (sesion_asistencia_id, inscripcion_id, estudiante_id,
                     estado_asistencia_id, observacion, registrado_por, registrado_en)
                VALUES
                    (:sesion_id, :inscripcion_id, :estudiante_id,
                     :estado_id, :observacion, :user_id, now())
                ON CONFLICT (id) DO NOTHING
            """),
            {
                "sesion_id": sesion_id,
                "inscripcion_id": item.inscripcion_id,
                "estudiante_id": item.estudiante_id,
                "estado_id": item.estado_asistencia_id,
                "observacion": item.observacion,
                "user_id": user_id,
            },
        )
        # Actualizar si ya existía para esa sesión e inscripción
        db.execute(
            text("""
                UPDATE sgetecba.detalle_asistencia
                SET estado_asistencia_id = :estado_id,
                    observacion = COALESCE(:observacion, observacion),
                    registrado_por = :user_id,
                    actualizado_en = now()
                WHERE sesion_asistencia_id = :sesion_id
                  AND inscripcion_id = :inscripcion_id
                  AND eliminado_en IS NULL
            """),
            {
                "sesion_id": sesion_id,
                "inscripcion_id": item.inscripcion_id,
                "estado_id": item.estado_asistencia_id,
                "observacion": item.observacion,
                "user_id": user_id,
            },
        )

    # 2. Recalcular conteos de la sesión
    conteo = db.execute(
        text("""
            SELECT
                COUNT(id) FILTER (WHERE estado_asistencia_id = 1) AS presentes,
                COUNT(id) FILTER (WHERE estado_asistencia_id = 2) AS faltas,
                COUNT(id) FILTER (WHERE estado_asistencia_id = 3) AS retrasos,
                COUNT(id) FILTER (WHERE estado_asistencia_id = 4) AS licencias
            FROM sgetecba.detalle_asistencia
            WHERE sesion_asistencia_id = :sesion_id AND eliminado_en IS NULL
        """),
        {"sesion_id": sesion_id},
    ).mappings().first()

    db.execute(
        text("""
            UPDATE sgetecba.sesiones_asistencia
            SET estado_sesion = 'PENDIENTE_CONFIRMACION',
                docente_asistio = true,
                conteo_presentes = :presentes,
                conteo_faltas = :faltas,
                conteo_retrasos = :retrasos,
                conteo_licencias = :licencias,
                observacion_general = COALESCE(CAST(:observacion AS TEXT), observacion_general),
                actualizado_en = now()
            WHERE id = :sesion_id
        """),
        {
            "sesion_id": sesion_id,
            "presentes": conteo["presentes"] if conteo else 0,
            "faltas": conteo["faltas"] if conteo else 0,
            "retrasos": conteo["retrasos"] if conteo else 0,
            "licencias": conteo["licencias"] if conteo else 0,
            "observacion": payload.observacion_general,
        },
    )
    db.commit()
    return get_sesion_by_id(db=db, sesion_id=sesion_id)


def confirmar_asistencia_asistente(
    db: Session,
    sesion_id: int,
    payload: ConfirmarAsistenciaAsistentePayload,
    user_id: int,
) -> SesionRead:
    """La Asistente confirma el aula (cambia a verde). Si el docente faltó, docente_asistio=false. Permite rectificar alumnos."""
    # 1. Aplicar rectificaciones si la asistente modificó algún estudiante
    for rect in payload.rectificaciones:
        # Obtener el estado previo para guardarlo como auditoría
        previo = db.execute(
            text("""
                SELECT estado_asistencia_id 
                FROM sgetecba.detalle_asistencia 
                WHERE sesion_asistencia_id = :sesion_id AND inscripcion_id = :inscripcion_id
                LIMIT 1
            """),
            {"sesion_id": sesion_id, "inscripcion_id": rect.inscripcion_id},
        ).scalar()

        db.execute(
            text("""
                UPDATE sgetecba.detalle_asistencia
                SET estado_asistencia_id = :nuevo_estado_id,
                    estado_original_docente_id = COALESCE(estado_original_docente_id, :previo),
                    modificado_por_asistente = true,
                    observacion = COALESCE(CAST(:observacion AS TEXT), observacion),
                    registrado_por = :user_id,
                    actualizado_en = now()
                WHERE sesion_asistencia_id = :sesion_id
                  AND inscripcion_id = :inscripcion_id
                  AND eliminado_en IS NULL
            """),
            {
                "sesion_id": sesion_id,
                "inscripcion_id": rect.inscripcion_id,
                "nuevo_estado_id": rect.nuevo_estado_id,
                "previo": previo,
                "observacion": rect.observacion,
                "user_id": user_id,
            },
        )

    # 2. Recalcular conteos
    conteo = db.execute(
        text("""
            SELECT
                COUNT(id) FILTER (WHERE estado_asistencia_id = 1) AS presentes,
                COUNT(id) FILTER (WHERE estado_asistencia_id = 2) AS faltas,
                COUNT(id) FILTER (WHERE estado_asistencia_id = 3) AS retrasos,
                COUNT(id) FILTER (WHERE estado_asistencia_id = 4) AS licencias
            FROM sgetecba.detalle_asistencia
            WHERE sesion_asistencia_id = :sesion_id AND eliminado_en IS NULL
        """),
        {"sesion_id": sesion_id},
    ).mappings().first()

    nuevo_estado = "CONFIRMADA" if payload.docente_asistio else "CONFIRMADA_SIN_DOCENTE"

    obs_extra = (payload.observacion_asistente or "").strip()
    obs_sql = "COALESCE(observacion_general || ' | ', '') || :obs" if obs_extra else "observacion_general"

    update_params = {
        "sesion_id": sesion_id,
        "nuevo_estado": nuevo_estado,
        "docente_asistio": payload.docente_asistio,
        "user_id": user_id,
        "presentes": conteo["presentes"] if conteo else 0,
        "faltas": conteo["faltas"] if conteo else 0,
        "retrasos": conteo["retrasos"] if conteo else 0,
        "licencias": conteo["licencias"] if conteo else 0,
    }
    if obs_extra:
        update_params["obs"] = obs_extra

    db.execute(
        text(f"""
            UPDATE sgetecba.sesiones_asistencia
            SET estado_sesion = :nuevo_estado,
                docente_asistio = :docente_asistio,
                verificado_por = :user_id,
                verificado_en = now(),
                conteo_presentes = :presentes,
                conteo_faltas = :faltas,
                conteo_retrasos = :retrasos,
                conteo_licencias = :licencias,
                observacion_general = {obs_sql},
                actualizado_en = now()
            WHERE id = :sesion_id
        """),
        update_params,
    )
    db.commit()
    return get_sesion_by_id(db=db, sesion_id=sesion_id)


# ── CRUD de Licencias Estudiantiles ──

def list_licencias(
    db: Session,
    estudiante_id: int | None = None,
    fecha: date | None = None,
) -> list[LicenciaRead]:
    filters = ["lic.eliminado_en IS NULL", "lic.activo = true"]
    params: dict = {}
    if estudiante_id:
        filters.append("lic.estudiante_id = :estudiante_id")
        params["estudiante_id"] = estudiante_id
    if fecha:
        filters.append(":fecha BETWEEN lic.fecha_inicio AND lic.fecha_fin")
        params["fecha"] = fecha

    where_sql = " AND ".join(filters)
    rows = db.execute(
        text(f"""
            SELECT
                lic.id,
                lic.estudiante_id,
                e.nombre_completo AS estudiante_nombre,
                e.cedula_identidad,
                lic.fecha_inicio,
                lic.fecha_fin,
                lic.motivo,
                lic.documento_adjunto,
                lic.activo,
                lic.registrado_por,
                u.nombre_completo AS registrado_por_nombre,
                lic.estado_anterior_id,
                lic.creado_en
            FROM sgetecba.licencias_estudiantes lic
            JOIN sgetecba.estudiantes e ON e.id = lic.estudiante_id
            LEFT JOIN sgetecba.usuarios u ON u.id = lic.registrado_por
            WHERE {where_sql}
            ORDER BY lic.fecha_inicio DESC
        """),
        params,
    ).mappings().all()

    return [
        LicenciaRead(
            id=int(r["id"]),
            estudiante_id=int(r["estudiante_id"]),
            estudiante_nombre=r["estudiante_nombre"],
            cedula_identidad=r.get("cedula_identidad"),
            fecha_inicio=r["fecha_inicio"],
            fecha_fin=r["fecha_fin"],
            motivo=r["motivo"],
            documento_adjunto=r.get("documento_adjunto"),
            activo=bool(r["activo"]),
            registrado_por=r.get("registrado_por"),
            registrado_por_nombre=r.get("registrado_por_nombre"),
            estado_anterior_id=r.get("estado_anterior_id"),
            creado_en=r["creado_en"],
        )
        for r in rows
    ]


def create_licencia(db: Session, data: LicenciaCreate, user_id: int) -> LicenciaRead:
    estado_anterior_id = data.estado_anterior_id
    actualizar_estado = bool(data.actualizar_estado)

    estudiante = db.execute(
        text("""
            SELECT e.estado_estudiante_id, UPPER(COALESCE(ee.codigo, '')) AS estado_codigo
            FROM sgetecba.estudiantes e
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            WHERE e.id = :eid
        """),
        {"eid": data.estudiante_id},
    ).mappings().first()

    if actualizar_estado and estudiante:
        if estudiante["estado_codigo"] == "LICENCIA":
            # Si ya estaba en licencia, conservamos el estado anterior registrado.
            if not estado_anterior_id or int(estado_anterior_id) == int(estudiante["estado_estudiante_id"] or 0):
                estado_anterior_id = db.execute(
                    text("""
                        SELECT estado_anterior_id
                        FROM sgetecba.licencias_estudiantes
                        WHERE estudiante_id = :eid
                          AND activo = TRUE
                          AND eliminado_en IS NULL
                          AND estado_anterior_id IS NOT NULL
                        ORDER BY id DESC
                        LIMIT 1
                    """),
                    {"eid": data.estudiante_id},
                ).scalar()
        elif not estado_anterior_id:
            estado_anterior_id = estudiante["estado_estudiante_id"]

    # Nunca guardamos LICENCIA como estado anterior.
    if estado_anterior_id:
        codigo_anterior = db.execute(
            text("SELECT UPPER(COALESCE(codigo, '')) FROM sgetecba.estados_estudiante WHERE id = :id"),
            {"id": int(estado_anterior_id)},
        ).scalar()
        if codigo_anterior == "LICENCIA":
            estado_anterior_id = None

    if actualizar_estado and not estado_anterior_id:
        estado_anterior_id = estado_retorno_por_defecto(db, data.estudiante_id)

    res = db.execute(
        text("""
            INSERT INTO sgetecba.licencias_estudiantes
                (estudiante_id, fecha_inicio, fecha_fin, motivo, documento_adjunto,
                 registrado_por, activo, estado_anterior_id)
            VALUES
                (:estudiante_id, :fecha_inicio, :fecha_fin, :motivo, :documento_adjunto,
                 :user_id, true, :estado_anterior_id)
            RETURNING id
        """),
        {
            "estudiante_id": data.estudiante_id,
            "fecha_inicio": data.fecha_inicio,
            "fecha_fin": data.fecha_fin,
            "motivo": data.motivo,
            "documento_adjunto": data.documento_adjunto,
            "user_id": user_id,
            "estado_anterior_id": estado_anterior_id,
        },
    )
    licencia_id = res.scalar_one()

    if actualizar_estado:
        db.execute(
            text("""
                UPDATE sgetecba.estudiantes
                SET estado_estudiante_id = (
                        SELECT id FROM sgetecba.estados_estudiante
                        WHERE UPPER(codigo) = 'LICENCIA' LIMIT 1
                    ),
                    actualizado_en = now()
                WHERE id = :eid
                  AND EXISTS (
                      SELECT 1 FROM sgetecba.estados_estudiante
                      WHERE UPPER(codigo) = 'LICENCIA'
                  )
            """),
            {"eid": data.estudiante_id},
        )

    # Si ya se llamó lista en esas fechas y tenía AUSENTE (id=2), cambiar automáticamente a JUSTIFICADO (id=4)
    db.execute(
        text("""
            UPDATE sgetecba.detalle_asistencia da
            SET estado_asistencia_id = 4,
                observacion = COALESCE(NULLIF(da.observacion, ''), :obs_auto)
            FROM sgetecba.sesiones_asistencia sa
            WHERE da.sesion_asistencia_id = sa.id
              AND da.estudiante_id = :estudiante_id
              AND da.estado_asistencia_id = 2
              AND sa.fecha_clase BETWEEN :fecha_inicio AND :fecha_fin
              AND da.eliminado_en IS NULL
              AND sa.eliminado_en IS NULL
        """),
        {
            "estudiante_id": data.estudiante_id,
            "fecha_inicio": data.fecha_inicio,
            "fecha_fin": data.fecha_fin,
            "obs_auto": f"Licencia: {data.motivo}",
        },
    )

    db.commit()
    lics = list_licencias(db=db, estudiante_id=data.estudiante_id)
    return next(l for l in lics if l.id == licencia_id)


def update_licencia(db: Session, licencia_id: int, data: LicenciaUpdate) -> LicenciaRead | None:
    row = db.execute(
        text("""
            SELECT id, estudiante_id
            FROM sgetecba.licencias_estudiantes
            WHERE id = :id AND eliminado_en IS NULL
        """),
        {"id": licencia_id},
    ).mappings().first()
    if not row:
        return None

    db.execute(
        text("""
            UPDATE sgetecba.licencias_estudiantes
            SET fecha_inicio = :fecha_inicio,
                fecha_fin = :fecha_fin,
                motivo = COALESCE(:motivo, motivo),
                actualizado_en = now()
            WHERE id = :id
        """),
        {
            "fecha_inicio": data.fecha_inicio,
            "fecha_fin": data.fecha_fin,
            "motivo": (data.motivo.strip() if isinstance(data.motivo, str) else data.motivo),
            "id": licencia_id,
        },
    )
    db.commit()
    lics = list_licencias(db=db, estudiante_id=int(row["estudiante_id"]))
    return next((l for l in lics if l.id == licencia_id), None)


def delete_licencia(db: Session, licencia_id: int) -> bool:
    res = db.execute(
        text("""
            UPDATE sgetecba.licencias_estudiantes
            SET activo = false, eliminado_en = now()
            WHERE id = :licencia_id AND eliminado_en IS NULL
        """),
        {"licencia_id": licencia_id},
    )
    db.commit()
    return res.rowcount > 0
