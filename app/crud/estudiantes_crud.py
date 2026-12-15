from math import ceil
import os

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.common import PageMeta, PaginatedResponse
from app.schemas.estudiantes import (
    EstadoEstudianteRead,
    EstudianteActivoUpdate,
    EstudianteCreate,
    EstudianteEstadoUpdate,
    EstudianteRead,
    EstudianteUpdate,
)
from app.services.estudiantes_identificadores import generar_identificadores

_UPLOADS_BASE = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "uploads", "estudiantes")
)


def _resolve_fotos(estudiante_id: int) -> tuple[str | None, str | None, str | None]:
    student_dir = os.path.join(_UPLOADS_BASE, str(estudiante_id))
    perfil, ci, diploma = None, None, None
    if os.path.isdir(student_dir):
        try:
            for fname in os.listdir(student_dir):
                base, _ = os.path.splitext(fname)
                base_lower = base.lower()
                if base_lower == "perfil" and not perfil:
                    perfil = f"/uploads/estudiantes/{estudiante_id}/{fname}"
                elif base_lower == "ci" and not ci:
                    ci = f"/uploads/estudiantes/{estudiante_id}/{fname}"
                elif base_lower == "diploma" and not diploma:
                    diploma = f"/uploads/estudiantes/{estudiante_id}/{fname}"
        except OSError:
            pass
    return perfil, ci, diploma

_SELECT_ESTUDIANTE = """
    SELECT
        e.id,
        e.cedula_identidad,
        e.emision_ci,
        e.extension_ci,
        e.nombres,
        e.apellido_paterno,
        e.apellido_materno,
        COALESCE(e.nombre_completo, '') AS nombre_completo,
        e.phone                         AS telefono,
        e.correo,
        e.correo_institucional,
        e.genero_id,
        g.nombre                        AS genero_nombre,
        e.estado_estudiante_id,
        ee.nombre                       AS estado_estudiante_nombre,
        e.observacion,
        e.activo,
        e.codigo_estudiante,
        COALESCE(e.trabaja, false)      AS trabaja,
        e.lugar_trabajo,
        e.horario_trabajo,
        e.plan_pago_id,
        e.carrera_id,
        e.carrera_preinscripcion_id,
        c.nombre                        AS carrera_nombre,
        f.nombre                        AS facultad_nombre,
        f.codigo                        AS facultad_codigo,
        e.fecha_nacimiento,
        e.fecha_inscripcion,
        e.gestion_ingreso,
        e.direccion,
        e.nombre_colegio,
        e.tipo_colegio,
        e.ciudad_colegio,
        e.anio_bachiller,
        e.anio_diploma,
        COALESCE(e.es_bth, false)       AS es_bth,
        e.apoderado_nombre,
        e.apoderado_relacion,
        e.apoderado_direccion,
        e.apoderado_ci,
        e.apoderado_telefono,
        e.referencia_nombre_completo,
        e.referencia_parentesco,
        e.referencia_telefono,
        e.turno_id,
        t.nombre                        AS turno_nombre,
        e.periodo_ingreso_id,
        e.tipo_inscripcion,
        e.registrado_por_id,
        u.nombre_completo               AS registrado_por_nombre,
        COALESCE(dup.repeticiones > 1, false) AS ci_duplicado
    FROM sgetecba.estudiantes e
    LEFT JOIN sgetecba.generos g ON g.id = e.genero_id
    LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
    LEFT JOIN sgetecba.carreras c ON c.id = e.carrera_id
    LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id
    LEFT JOIN sgetecba.turnos t ON t.id = e.turno_id
    LEFT JOIN sgetecba.usuarios u ON u.id = e.registrado_por_id
    LEFT JOIN (
        SELECT cedula_identidad, COUNT(*) AS repeticiones
        FROM sgetecba.estudiantes
        WHERE cedula_identidad IS NOT NULL AND TRIM(cedula_identidad) <> '' AND eliminado_en IS NULL
        GROUP BY cedula_identidad
        HAVING COUNT(*) > 1
    ) dup ON dup.cedula_identidad = e.cedula_identidad
"""


def _serialize_estudiante(row: dict) -> EstudianteRead:
    foto_perfil, foto_ci, foto_diploma = _resolve_fotos(int(row["id"]))
    return EstudianteRead(
        id=int(row["id"]),
        cedula_identidad=row.get("cedula_identidad"),
        emision_ci=row.get("emision_ci"),
        extension_ci=row.get("extension_ci"),
        nombres=row["nombres"],
        apellido_paterno=row.get("apellido_paterno"),
        apellido_materno=row.get("apellido_materno"),
        nombre_completo=row["nombre_completo"],
        telefono=row.get("telefono"),
        correo=row.get("correo"),
        correo_institucional=row.get("correo_institucional"),
        genero_id=row.get("genero_id"),
        genero_nombre=row.get("genero_nombre"),
        estado_estudiante_id=int(row["estado_estudiante_id"]) if row.get("estado_estudiante_id") else None,
        estado_estudiante_nombre=row.get("estado_estudiante_nombre"),
        observacion=row.get("observacion"),
        activo=bool(row["activo"]),
        codigo_estudiante=row.get("codigo_estudiante"),
        trabaja=bool(row.get("trabaja", False)),
        lugar_trabajo=row.get("lugar_trabajo"),
        horario_trabajo=row.get("horario_trabajo"),
        plan_pago_id=int(row["plan_pago_id"]) if row.get("plan_pago_id") else None,
        plan_pago_nombre=None,
        carrera_id=int(row["carrera_id"]) if row.get("carrera_id") else None,
        carrera_preinscripcion_id=(
            int(row["carrera_preinscripcion_id"])
            if row.get("carrera_preinscripcion_id")
            else None
        ),
        carrera_nombre=row.get("carrera_nombre"),
        facultad_nombre=row.get("facultad_nombre"),
        facultad_codigo=row.get("facultad_codigo"),
        fecha_nacimiento=row.get("fecha_nacimiento"),
        fecha_inscripcion=row.get("fecha_inscripcion"),
        gestion_ingreso=row.get("gestion_ingreso"),
        direccion=row.get("direccion"),
        nombre_colegio=row.get("nombre_colegio"),
        tipo_colegio=row.get("tipo_colegio"),
        ciudad_colegio=row.get("ciudad_colegio"),
        anio_bachiller=int(row["anio_bachiller"]) if row.get("anio_bachiller") else None,
        anio_diploma=int(row["anio_diploma"]) if row.get("anio_diploma") else None,
        es_bth=bool(row.get("es_bth", False)),
        apoderado_nombre=row.get("apoderado_nombre"),
        apoderado_relacion=row.get("apoderado_relacion"),
        apoderado_direccion=row.get("apoderado_direccion"),
        apoderado_ci=row.get("apoderado_ci"),
        apoderado_telefono=row.get("apoderado_telefono"),
        referencia_nombre_completo=row.get("referencia_nombre_completo"),
        referencia_parentesco=row.get("referencia_parentesco"),
        referencia_telefono=row.get("referencia_telefono"),
        turno_id=int(row["turno_id"]) if row.get("turno_id") else None,
        turno_nombre=row.get("turno_nombre"),
        periodo_ingreso_id=int(row["periodo_ingreso_id"]) if row.get("periodo_ingreso_id") else None,
        tipo_inscripcion=row.get("tipo_inscripcion"),
        registrado_por_id=int(row["registrado_por_id"]) if row.get("registrado_por_id") else None,
        registrado_por_nombre=row.get("registrado_por_nombre"),
        foto_perfil_url=foto_perfil,
        foto_ci_url=foto_ci,
        foto_diploma_url=foto_diploma,
        ci_duplicado=bool(row.get("ci_duplicado", False)),
    )


def list_estudiantes(
    db: Session,
    page: int = 1,
    page_size: int = 10,
    search: str | None = None,
    estado_estudiante_id: int | None = None,
    genero_id: int | None = None,
    activo: bool | None = None,
    registrado_por_id: int | None = None,
    ci_duplicado: bool | None = None,
) -> PaginatedResponse[EstudianteRead]:
    search_value = search.strip() if search else ""

    params: dict = {
        "offset": (page - 1) * page_size,
        "limit": page_size,
    }

    filters = ["e.eliminado_en IS NULL"]
    if search_value:
        params["search"] = f"%{search_value}%"
        filters.append(
            """(
                COALESCE(e.nombre_completo, '') ILIKE :search
                OR COALESCE(e.nombres, '') ILIKE :search
                OR COALESCE(e.apellido_paterno, '') ILIKE :search
                OR COALESCE(e.apellido_materno, '') ILIKE :search
                OR COALESCE(e.cedula_identidad, '') ILIKE :search
            )"""
        )
    if estado_estudiante_id is not None:
        filters.append("e.estado_estudiante_id = :estado_estudiante_id")
        params["estado_estudiante_id"] = estado_estudiante_id
    if genero_id is not None:
        filters.append("e.genero_id = :genero_id")
        params["genero_id"] = genero_id
    if activo is not None:
        filters.append("e.activo = :activo")
        params["activo"] = activo
    if registrado_por_id is not None:
        filters.append("e.registrado_por_id = :registrado_por_id")
        params["registrado_por_id"] = registrado_por_id
    if ci_duplicado is True:
        filters.append("""(
            e.cedula_identidad IN (
                SELECT cedula_identidad
                FROM sgetecba.estudiantes
                WHERE cedula_identidad IS NOT NULL AND TRIM(cedula_identidad) <> '' AND eliminado_en IS NULL
                GROUP BY cedula_identidad
                HAVING COUNT(*) > 1
            )
        )""")

    where_sql = " AND ".join(filters)

    total = db.execute(
        text(f"SELECT COUNT(1) FROM sgetecba.estudiantes e WHERE {where_sql}"),
        params,
    ).scalar_one()
    total_pages = ceil(total / page_size) if total else 0

    rows = (
        db.execute(
            text(f"{_SELECT_ESTUDIANTE} WHERE {where_sql} ORDER BY e.nombre_completo ASC, e.id ASC OFFSET :offset LIMIT :limit"),
            params,
        )
        .mappings()
        .all()
    )

    return PaginatedResponse(
        items=[_serialize_estudiante(row) for row in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=total_pages),
    )


def get_estudiante_by_id(db: Session, estudiante_id: int) -> EstudianteRead | None:
    row = (
        db.execute(
            text(f"{_SELECT_ESTUDIANTE} WHERE e.id = :estudiante_id AND e.eliminado_en IS NULL LIMIT 1"),
            {"estudiante_id": estudiante_id},
        )
        .mappings()
        .first()
    )
    if not row:
        return None
    return _serialize_estudiante(row)


_COLS_NO_EXISTEN: frozenset[str] = frozenset()


def _normalizar_codigo(codigo: str | None) -> str | None:
    if not codigo:
        return None
    codigo = codigo.strip().upper()
    return codigo or None


def create_estudiante(db: Session, data: EstudianteCreate, registrado_por_id: int | None = None) -> EstudianteRead:
    if data.cedula_identidad:
        existing = db.execute(
            text("SELECT id FROM sgetecba.estudiantes WHERE cedula_identidad = :ci AND eliminado_en IS NULL LIMIT 1"),
            {"ci": data.cedula_identidad},
        ).scalar_one_or_none()
        if existing:
            dup_tag = "[REVISAR: Carnet duplicado]"
            if dup_tag not in (data.observacion or ""):
                data.observacion = f"{data.observacion} {dup_tag}".strip() if data.observacion else dup_tag

    rpid = data.registrado_por_id or registrado_por_id

    codigo_estudiante = _normalizar_codigo(data.codigo_estudiante)
    if codigo_estudiante:
        taken = db.execute(
            text("SELECT id FROM sgetecba.estudiantes WHERE codigo_estudiante = :cod AND eliminado_en IS NULL LIMIT 1"),
            {"cod": codigo_estudiante},
        ).scalar_one_or_none()
        if taken:
            codigo_estudiante = None

    correo_institucional = data.correo_institucional
    if not codigo_estudiante or not correo_institucional:
        anio_ingreso = None
        fecha_referencia = data.gestion_ingreso or data.fecha_inscripcion
        if fecha_referencia:
            anio_ingreso = fecha_referencia.year
        generado = generar_identificadores(
            db,
            carrera_id=data.carrera_id,
            nombres=data.nombres,
            apellido_paterno=data.apellido_paterno,
            apellido_materno=data.apellido_materno,
            anio_ingreso=anio_ingreso,
            bloquear=True,
        )
        codigo_estudiante = codigo_estudiante or generado["codigo_estudiante"]
        correo_institucional = correo_institucional or generado["correo_institucional"]

    insert_params = {
        "cedula_identidad":            data.cedula_identidad,
        "emision_ci":                  data.emision_ci,
        "extension_ci":                data.extension_ci,
        "codigo_estudiante":           codigo_estudiante,
        "nombres":                     data.nombres,
        "apellido_paterno":            data.apellido_paterno,
        "apellido_materno":            data.apellido_materno,
        "genero_id":                   data.genero_id,
        "phone":                       data.telefono,
        "correo":                      data.correo,
        "estado_estudiante_id":        data.estado_estudiante_id,
        "observacion":                 data.observacion,
        "activo":                      data.activo,
        "trabaja":                     data.trabaja,
        "lugar_trabajo":               data.lugar_trabajo,
        "horario_trabajo":             data.horario_trabajo,
        "plan_pago_id":                data.plan_pago_id,
        "carrera_id":                  data.carrera_id,
        "carrera_preinscripcion_id":   data.carrera_id,
        "fecha_inscripcion":           data.fecha_inscripcion,
        "fecha_nacimiento":            data.fecha_nacimiento,
        "gestion_ingreso":             data.gestion_ingreso,
        "direccion":                   data.direccion,
        "nombre_colegio":              data.nombre_colegio,
        "tipo_colegio":                data.tipo_colegio,
        "ciudad_colegio":              data.ciudad_colegio,
        "anio_bachiller":              data.anio_bachiller,
        "anio_diploma":                data.anio_diploma,
        "es_bth":                      data.es_bth,
        "apoderado_nombre":            data.apoderado_nombre,
        "apoderado_relacion":          data.apoderado_relacion,
        "apoderado_direccion":         data.apoderado_direccion,
        "apoderado_ci":                data.apoderado_ci,
        "apoderado_telefono":          data.apoderado_telefono,
        "referencia_nombre_completo": data.referencia_nombre_completo,
        "referencia_parentesco":       data.referencia_parentesco,
        "referencia_telefono":         data.referencia_telefono,
        "turno_id":                    data.turno_id,
        "periodo_ingreso_id":          data.periodo_ingreso_id,
        "tipo_inscripcion":            data.tipo_inscripcion or "NUEVO",
        "registrado_por_id":           rpid,
        "correo_institucional":        correo_institucional,
    }
    result = db.execute(
        text("""
            INSERT INTO sgetecba.estudiantes (
                cedula_identidad, emision_ci, extension_ci, codigo_estudiante, nombres, apellido_paterno, apellido_materno,
                genero_id, phone, correo, estado_estudiante_id, observacion, activo,
                trabaja, lugar_trabajo, horario_trabajo, plan_pago_id, carrera_id, fecha_inscripcion,
                fecha_nacimiento, gestion_ingreso, direccion,
                nombre_colegio, tipo_colegio, ciudad_colegio, anio_bachiller, anio_diploma, es_bth,
                apoderado_nombre, apoderado_relacion, apoderado_direccion, apoderado_ci, apoderado_telefono,
                referencia_nombre_completo, referencia_parentesco, referencia_telefono,
                turno_id, periodo_ingreso_id, tipo_inscripcion, registrado_por_id, correo_institucional,
                carrera_preinscripcion_id
            )
            VALUES (
                :cedula_identidad, :emision_ci, :extension_ci, :codigo_estudiante, :nombres, :apellido_paterno, :apellido_materno,
                :genero_id, :phone, :correo, :estado_estudiante_id, :observacion, :activo,
                :trabaja, :lugar_trabajo, :horario_trabajo, :plan_pago_id, :carrera_id, :fecha_inscripcion,
                :fecha_nacimiento, :gestion_ingreso, :direccion,
                :nombre_colegio, :tipo_colegio, :ciudad_colegio, :anio_bachiller, :anio_diploma, :es_bth,
                :apoderado_nombre, :apoderado_relacion, :apoderado_direccion, :apoderado_ci, :apoderado_telefono,
                :referencia_nombre_completo, :referencia_parentesco, :referencia_telefono,
                :turno_id, :periodo_ingreso_id, :tipo_inscripcion, :registrado_por_id, :correo_institucional,
                :carrera_preinscripcion_id
            )
            RETURNING id
        """),
        insert_params,
    )
    new_id = result.scalar_one()
    db.commit()
    return get_estudiante_by_id(db=db, estudiante_id=new_id)


def update_estudiante(db: Session, estudiante_id: int, data: EstudianteUpdate) -> EstudianteRead | None:
    fields = {k: v for k, v in data.model_dump(exclude_unset=True).items() if k not in _COLS_NO_EXISTEN}
    if not fields:
        return get_estudiante_by_id(db=db, estudiante_id=estudiante_id)

    if "telefono" in fields:
        fields["phone"] = fields.pop("telefono")

    if "carrera_id" in fields:
        estado_actual = db.execute(
            text("""
                SELECT ee.codigo
                FROM sgetecba.estudiantes e
                LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
                WHERE e.id = :estudiante_id AND e.eliminado_en IS NULL
            """),
            {"estudiante_id": estudiante_id},
        ).scalar()
        if estado_actual == "PREINSCRITO":
            fields["carrera_preinscripcion_id"] = fields["carrera_id"]

    if "codigo_estudiante" in fields:
        fields["codigo_estudiante"] = _normalizar_codigo(fields["codigo_estudiante"])

    set_clauses = ", ".join(f"{col} = :{col}" for col in fields)
    fields["estudiante_id"] = estudiante_id

    db.execute(
        text(f"UPDATE sgetecba.estudiantes SET {set_clauses} WHERE id = :estudiante_id AND eliminado_en IS NULL"),
        fields,
    )
    db.commit()
    return get_estudiante_by_id(db=db, estudiante_id=estudiante_id)


def delete_estudiante(db: Session, estudiante_id: int) -> bool:
    result = db.execute(
        text("UPDATE sgetecba.estudiantes SET eliminado_en = now(), activo = false WHERE id = :estudiante_id AND eliminado_en IS NULL"),
        {"estudiante_id": estudiante_id},
    )
    db.commit()
    return result.rowcount > 0


def update_estado_estudiante(
    db: Session,
    estudiante_id: int,
    data: EstudianteEstadoUpdate,
    user_id: int | None = None,
) -> EstudianteRead | None:
    actual = db.execute(
        text("""
            SELECT estado_estudiante_id
            FROM sgetecba.estudiantes
            WHERE id = :estudiante_id AND eliminado_en IS NULL
        """),
        {"estudiante_id": estudiante_id},
    ).scalar()
    if actual is None:
        return None

    db.execute(
        text("""
            UPDATE sgetecba.estudiantes
            SET estado_estudiante_id = :estado_estudiante_id,
                actualizado_en = now()
            WHERE id = :estudiante_id AND eliminado_en IS NULL
        """),
        {"estado_estudiante_id": data.estado_estudiante_id, "estudiante_id": estudiante_id},
    )

    # Si el estudiante sale del estado LICENCIA, cerramos sus licencias activas.
    db.execute(
        text("""
            UPDATE sgetecba.licencias_estudiantes
            SET activo = FALSE,
                actualizado_en = now()
            WHERE estudiante_id = :eid
              AND activo = TRUE
              AND eliminado_en IS NULL
              AND :nuevo <> (
                  SELECT id FROM sgetecba.estados_estudiante
                  WHERE UPPER(codigo) = 'LICENCIA' LIMIT 1
              )
        """),
        {"eid": estudiante_id, "nuevo": int(data.estado_estudiante_id)},
    )

    if int(actual) != int(data.estado_estudiante_id):
        db.execute(
            text("""
                INSERT INTO sgetecba.historial_estados_estudiante
                    (estudiante_id, estado_anterior_id, estado_nuevo_id, causa,
                     observacion, documento_url, registrado_por_id)
                VALUES
                    (:eid, :anterior, :nuevo, :causa, :observacion, :documento, :uid)
            """),
            {
                "eid": estudiante_id,
                "anterior": int(actual),
                "nuevo": int(data.estado_estudiante_id),
                "causa": data.causa,
                "observacion": data.observacion,
                "documento": data.documento_url,
                "uid": user_id,
            },
        )

    db.commit()
    return get_estudiante_by_id(db=db, estudiante_id=estudiante_id)


def update_activo_estudiante(db: Session, estudiante_id: int, data: EstudianteActivoUpdate) -> EstudianteRead | None:
    db.execute(
        text("UPDATE sgetecba.estudiantes SET activo = :activo WHERE id = :estudiante_id AND eliminado_en IS NULL"),
        {"activo": data.activo, "estudiante_id": estudiante_id},
    )
    db.commit()
    return get_estudiante_by_id(db=db, estudiante_id=estudiante_id)


def list_estados_estudiante(db: Session) -> list[EstadoEstudianteRead]:
    rows = db.execute(
        text("SELECT id, nombre FROM sgetecba.estados_estudiante ORDER BY id")
    ).mappings().all()
    return [EstadoEstudianteRead(id=row["id"], nombre=row["nombre"]) for row in rows]
