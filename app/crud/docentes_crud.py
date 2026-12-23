from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.docentes import AsignacionCreate, AsignacionRead, DocenteCreate, DocenteRead, DocenteUpdate

_SELECT_DOCENTE = """
    SELECT d.id, d.codigo_docente, d.nombres, d.apellidos, d.cedula_identidad,
           d.emision_ci, d.phone, COALESCE(d.correo::text, u.correo::text) AS correo, d.profesion,
           d.activo, d.creado_en, d.actualizado_en,
           u.nombre_usuario, u.id AS usuario_id
    FROM sgetecba.docentes d
    LEFT JOIN sgetecba.usuarios u ON u.id = d.usuario_id
"""

_SELECT_ASIGNACION = """
    SELECT
        ad.id,
        ad.docente_id,
        ad.oferta_asignatura_id,
        ad.activo,
        ad.fecha_inicio,
        ad.fecha_fin,
        CONCAT(d.nombres, ' ', d.apellidos)  AS docente_nombre,
        asig.nombre                          AS asignatura_nombre,
        c.nombre                             AS carrera_nombre,
        pa.nombre                            AS periodo_nombre,
        ad.creado_en,
        ad.actualizado_en
    FROM sgetecba.asignaciones_docente ad
    JOIN sgetecba.docentes d                  ON d.id  = ad.docente_id
    JOIN sgetecba.ofertas_asignaturas oa      ON oa.id = ad.oferta_asignatura_id
    JOIN sgetecba.asignaturas asig            ON asig.id = oa.asignatura_id
    LEFT JOIN sgetecba.carreras c             ON c.id  = oa.carrera_id
    LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
"""


def _serialize_docente(row: dict) -> DocenteRead:
    return DocenteRead(
        id=row["id"],
        codigo_docente=row.get("codigo_docente"),
        nombres=row.get("nombres"),
        apellidos=row.get("apellidos"),
        cedula_identidad=row.get("cedula_identidad"),
        emision_ci=row.get("emision_ci"),
        phone=row.get("phone"),
        correo=row.get("correo"),
        profesion=row.get("profesion"),
        activo=row["activo"],
        usuario_id=row.get("usuario_id"),
        nombre_usuario=row.get("nombre_usuario"),
        creado_en=row["creado_en"],
        actualizado_en=row["actualizado_en"],
    )


def _serialize_asignacion(row: dict) -> AsignacionRead:
    return AsignacionRead(
        id=row["id"],
        docente_id=row["docente_id"],
        oferta_asignatura_id=row["oferta_asignatura_id"],
        activo=row["activo"],
        fecha_inicio=row.get("fecha_inicio"),
        fecha_fin=row.get("fecha_fin"),
        docente_nombre=row.get("docente_nombre"),
        asignatura_nombre=row.get("asignatura_nombre"),
        carrera_nombre=row.get("carrera_nombre"),
        periodo_nombre=row.get("periodo_nombre"),
        creado_en=row["creado_en"],
        actualizado_en=row["actualizado_en"],
    )


def list_docentes(
    db: Session,
    solo_activos: bool = False,
    search: str | None = None,
) -> list[DocenteRead]:
    filters = ["d.eliminado_en IS NULL"]
    params: dict = {}

    if solo_activos:
        filters.append("d.activo = TRUE")

    if search:
        filters.append("""
            (
                COALESCE(d.nombres, '') ILIKE :search
                OR COALESCE(d.apellidos, '') ILIKE :search
                OR COALESCE(d.cedula_identidad, '') ILIKE :search
                OR COALESCE(d.codigo_docente, '') ILIKE :search
                OR COALESCE(d.correo, '') ILIKE :search
                OR COALESCE(u.correo, '') ILIKE :search
                OR COALESCE(u.nombre_usuario, '') ILIKE :search
            )
        """)
        params["search"] = f"%{search.strip()}%"

    where = " AND ".join(filters)
    rows = db.execute(
        text(f"{_SELECT_DOCENTE} WHERE {where} ORDER BY d.apellidos, d.nombres"),
        params,
    ).mappings().all()
    return [_serialize_docente(r) for r in rows]


def get_docente_by_id(db: Session, docente_id: int) -> DocenteRead | None:
    row = (
        db.execute(
            text(f"{_SELECT_DOCENTE} WHERE d.id = :docente_id AND d.eliminado_en IS NULL LIMIT 1"),
            {"docente_id": docente_id},
        )
        .mappings()
        .first()
    )
    return _serialize_docente(row) if row else None


def create_docente(db: Session, data: DocenteCreate, nombre_usuario: str, password_hash: str) -> DocenteRead:
    result = db.execute(
        text("""
            INSERT INTO sgetecba.usuarios
                (nombre_usuario, nombre_completo, correo, hash_contrasena, activo, creado_en, actualizado_en)
            VALUES
                (:nombre_usuario, :nombre_completo, :correo, :hash_contrasena, TRUE, now(), now())
            RETURNING id
        """),
        {
            "nombre_usuario": nombre_usuario,
            "nombre_completo": f"{data.nombres} {data.apellidos}",
            "correo": data.correo,
            "hash_contrasena": password_hash,
        },
    )
    usuario_id = result.scalar_one()

    rol_row = db.execute(
        text("SELECT id FROM sgetecba.roles WHERE codigo = 'DOCENTE' LIMIT 1")
    ).first()
    if rol_row:
        db.execute(
            text("""
                INSERT INTO sgetecba.usuario_roles (usuario_id, rol_id, creado_en)
                VALUES (:usuario_id, :rol_id, now())
            """),
            {"usuario_id": usuario_id, "rol_id": rol_row[0]},
        )

    result2 = db.execute(
        text("""
            INSERT INTO sgetecba.docentes
                (codigo_docente, nombres, apellidos, cedula_identidad, emision_ci,
                 phone, correo, profesion, usuario_id, activo, creado_en, actualizado_en)
            VALUES
                (:codigo_docente, :nombres, :apellidos, :cedula_identidad, :emision_ci,
                 :phone, :correo, :profesion, :usuario_id, TRUE, now(), now())
            RETURNING id
        """),
        {**data.model_dump(exclude={"nombre_usuario", "password"}), "usuario_id": usuario_id},
    )
    db.commit()
    return get_docente_by_id(db=db, docente_id=result2.scalar_one())


def update_docente(db: Session, docente_id: int, data: DocenteUpdate) -> DocenteRead | None:
    fields = data.model_dump(exclude_unset=True)
    if not fields:
        return get_docente_by_id(db=db, docente_id=docente_id)

    set_clauses = ", ".join(f"{col} = :{col}" for col in fields)
    fields["docente_id"] = docente_id
    db.execute(
        text(f"""
            UPDATE sgetecba.docentes
            SET {set_clauses}, actualizado_en = now()
            WHERE id = :docente_id AND eliminado_en IS NULL
        """),
        fields,
    )

    update_u: dict = {}
    u_sets = []
    nombres = fields.get("nombres")
    apellidos = fields.get("apellidos")
    correo = fields.get("correo")

    if nombres or apellidos:
        docente_row = db.execute(
            text("SELECT usuario_id, nombres, apellidos FROM sgetecba.docentes WHERE id = :id LIMIT 1"),
            {"id": docente_id},
        ).mappings().first()
        if docente_row and docente_row["usuario_id"]:
            n = nombres if nombres else docente_row["nombres"]
            a = apellidos if apellidos else docente_row["apellidos"]
            update_u["uid"] = docente_row["usuario_id"]
            update_u["nombre_completo"] = f"{n} {a}"
            u_sets.append("nombre_completo = :nombre_completo")

    if correo:
        if not update_u.get("uid"):
            docente_row = db.execute(
                text("SELECT usuario_id FROM sgetecba.docentes WHERE id = :id LIMIT 1"),
                {"id": docente_id},
            ).mappings().first()
            if docente_row and docente_row["usuario_id"]:
                update_u["uid"] = docente_row["usuario_id"]
        if update_u.get("uid"):
            correo_norm = str(correo).strip().lower()
            update_u["correo"] = correo_norm
            u_sets.append("correo = :correo")
            # El usuario de acceso docente es su correo institucional.
            login_tomado = db.execute(
                text("""
                    SELECT id FROM sgetecba.usuarios
                    WHERE UPPER(nombre_usuario) = UPPER(:login)
                      AND id <> :uid AND eliminado_en IS NULL
                    LIMIT 1
                """),
                {"login": correo_norm, "uid": update_u["uid"]},
            ).first()
            if not login_tomado:
                update_u["nombre_usuario"] = correo_norm
                u_sets.append("nombre_usuario = :nombre_usuario")

    if u_sets and update_u.get("uid"):
        db.execute(
            text(f"UPDATE sgetecba.usuarios SET {', '.join(u_sets)}, actualizado_en = now() WHERE id = :uid"),
            update_u,
        )

    db.commit()
    return get_docente_by_id(db=db, docente_id=docente_id)


def delete_docente(db: Session, docente_id: int) -> bool:
    result = db.execute(
        text("""
            UPDATE sgetecba.docentes
            SET eliminado_en = now(), activo = FALSE, actualizado_en = now()
            WHERE id = :docente_id AND eliminado_en IS NULL
        """),
        {"docente_id": docente_id},
    )
    db.commit()
    return result.rowcount > 0


def list_asignaciones(
    db: Session,
    docente_id: int | None = None,
    oferta_asignatura_id: int | None = None,
) -> list[AsignacionRead]:
    filters = ["ad.eliminado_en IS NULL"]
    params: dict = {}

    if docente_id is not None:
        filters.append("ad.docente_id = :docente_id")
        params["docente_id"] = docente_id

    if oferta_asignatura_id is not None:
        filters.append("ad.oferta_asignatura_id = :oferta_asignatura_id")
        params["oferta_asignatura_id"] = oferta_asignatura_id

    where = " AND ".join(filters)
    rows = db.execute(
        text(f"{_SELECT_ASIGNACION} WHERE {where} ORDER BY ad.id DESC"),
        params,
    ).mappings().all()
    return [_serialize_asignacion(r) for r in rows]


def create_asignacion(db: Session, data: AsignacionCreate) -> AsignacionRead:
    # Si existe un registro soft-deleted para el mismo par docente+oferta,
    # reactivarlo en lugar de insertar (el full UNIQUE constraint bloquea el INSERT).
    existing = db.execute(
        text("""
            SELECT id FROM sgetecba.asignaciones_docente
            WHERE docente_id = :docente_id
              AND oferta_asignatura_id = :oferta_asignatura_id
              AND eliminado_en IS NOT NULL
            LIMIT 1
        """),
        {"docente_id": data.docente_id, "oferta_asignatura_id": data.oferta_asignatura_id},
    ).first()

    if existing:
        db.execute(
            text("""
                UPDATE sgetecba.asignaciones_docente
                SET eliminado_en = NULL, activo = TRUE, actualizado_en = now()
                WHERE id = :id
            """),
            {"id": existing[0]},
        )
        db.commit()
        asignacion_id = existing[0]
    else:
        result = db.execute(
            text("""
                INSERT INTO sgetecba.asignaciones_docente
                    (docente_id, oferta_asignatura_id, fecha_inicio, fecha_fin, activo, creado_en, actualizado_en)
                VALUES
                    (:docente_id, :oferta_asignatura_id, :fecha_inicio, :fecha_fin, TRUE, now(), now())
                RETURNING id
            """),
            data.model_dump(),
        )
        db.commit()
        asignacion_id = result.scalar_one()

    row = db.execute(
        text(f"{_SELECT_ASIGNACION} WHERE ad.id = :asignacion_id LIMIT 1"),
        {"asignacion_id": asignacion_id},
    ).mappings().first()
    return _serialize_asignacion(row)


def delete_asignacion(db: Session, asignacion_id: int) -> bool:
    result = db.execute(
        text("""
            UPDATE sgetecba.asignaciones_docente
            SET eliminado_en = now(), activo = FALSE, actualizado_en = now()
            WHERE id = :asignacion_id AND eliminado_en IS NULL
        """),
        {"asignacion_id": asignacion_id},
    )
    db.commit()
    return result.rowcount > 0