from datetime import date, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.docente import (
    AsignaturaDocente,
    DetalleOfertaDocente,
    EstudianteOfertaDocente,
    HorarioClaseOut,
    HorarioOfertaCreate,
    HorarioOfertaOut,
    HorarioSimple,
    OfertaDisponible,
    SesionOut,
)

DIAS_VALIDOS = frozenset(range(1, 8))
FLUSH_CADA = 100


def _get_docente_id(db: Session, usuario_id: int) -> int:
    row = db.execute(
        text("SELECT id FROM sgetecba.docentes WHERE usuario_id = :uid AND eliminado_en IS NULL LIMIT 1"),
        {"uid": usuario_id},
    ).first()
    if not row:
        raise ValueError("El usuario no tiene un docente asociado.")
    return row[0]


def _generar_fechas(fecha_inicio: date, fecha_fin: date, dias: list[int]) -> list[date]:
    fechas = []
    delta = fecha_fin - fecha_inicio
    for i in range(delta.days + 1):
        d = fecha_inicio + timedelta(days=i)
        if d.isoweekday() in dias:
            fechas.append(d)
    return fechas


def get_mis_asignaturas(db: Session, usuario_id: int) -> list[AsignaturaDocente]:
    docente_id = _get_docente_id(db, usuario_id)
    rows = db.execute(text("""
        SELECT
            ad.id                   AS asignacion_id,
            oa.id                   AS oferta_id,
            a.id                    AS asignatura_id,
            a.codigo                AS asignatura_codigo,
            a.nombre                AS asignatura_nombre,
            c.id                    AS carrera_id,
            c.codigo                AS carrera_codigo,
            COALESCE(c.nombre, 'Curso libre') AS carrera_nombre,
            f.nombre                AS facultad_nombre,
            pa.nombre               AS periodo_nombre,
            pa.fecha_inicio         AS fecha_inicio,
            pa.fecha_fin            AS fecha_fin,
            na.id                   AS nivel_academico_id,
            na.nombre               AS nivel_nombre,
            t.id                    AS turno_id,
            t.nombre                AS turno_nombre,
            g.id                    AS grupo_id,
            g.nombre                AS grupo_nombre,
            (
                SELECT COUNT(DISTINCT i.estudiante_id)
                FROM sgetecba.inscripciones i
                WHERE i.oferta_asignatura_id = oa.id
                  AND i.eliminado_en IS NULL
                  AND i.activo = true
            ) AS total_estudiantes
        FROM sgetecba.asignaciones_docente ad
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = ad.oferta_asignatura_id
            AND oa.eliminado_en IS NULL
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
            AND a.eliminado_en IS NULL
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
            AND c.eliminado_en IS NULL
        LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id
        JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
            AND pa.eliminado_en IS NULL
            AND pa.actual = true
            AND pa.activo = true
        LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
        WHERE ad.docente_id = :docente_id
          AND ad.activo = true
          AND ad.eliminado_en IS NULL
        ORDER BY c.nombre, na.id, a.nombre
    """), {"docente_id": docente_id}).mappings().all()

    oferta_ids = [r["oferta_id"] for r in rows]
    horarios_por_oferta: dict[int, list[HorarioSimple]] = {}
    if oferta_ids:
        h_rows = db.execute(text("""
            SELECT id, oferta_asignatura_id, dia_semana, hora_inicio, hora_fin
            FROM sgetecba.horario_clases
            WHERE oferta_asignatura_id = ANY(:oids)
              AND eliminado_en IS NULL
              AND activo = true
            ORDER BY dia_semana, hora_inicio
        """), {"oids": oferta_ids}).mappings().all()
        for hr in h_rows:
            horarios_por_oferta.setdefault(hr["oferta_asignatura_id"], []).append(
                HorarioSimple(
                    id=hr["id"],
                    dia_semana=hr["dia_semana"],
                    hora_inicio=hr["hora_inicio"],
                    hora_fin=hr["hora_fin"],
                    aula=None,
                )
            )

    return [
        AsignaturaDocente(
            asignacion_id=r["asignacion_id"],
            oferta_id=r["oferta_id"],
            asignatura_id=r["asignatura_id"],
            asignatura_codigo=r.get("asignatura_codigo"),
            asignatura_nombre=r["asignatura_nombre"],
            carrera_id=r.get("carrera_id"),
            carrera_codigo=r.get("carrera_codigo"),
            carrera_nombre=r["carrera_nombre"],
            facultad_nombre=r.get("facultad_nombre"),
            periodo_nombre=r["periodo_nombre"] or "",
            fecha_inicio=r.get("fecha_inicio"),
            fecha_fin=r.get("fecha_fin"),
            nivel_academico_id=r.get("nivel_academico_id"),
            nivel_nombre=r.get("nivel_nombre"),
            turno_id=r.get("turno_id"),
            turno_nombre=r.get("turno_nombre"),
            grupo_id=r.get("grupo_id"),
            grupo_nombre=r.get("grupo_nombre"),
            aula=None,
            total_estudiantes=r["total_estudiantes"] or 0,
            horarios=horarios_por_oferta.get(r["oferta_id"], []),
        )
        for r in rows
    ]


def get_estudiantes_de_oferta(db: Session, usuario_id: int, oferta_id: int) -> DetalleOfertaDocente:
    docente_id = _get_docente_id(db, usuario_id)

    # Validar que esta oferta esté asignada a este docente
    asignacion = db.execute(text("""
        SELECT ad.id
        FROM sgetecba.asignaciones_docente ad
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = ad.oferta_asignatura_id
            AND oa.eliminado_en IS NULL
        JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
            AND pa.eliminado_en IS NULL
            AND pa.actual = true
            AND pa.activo = true
        WHERE ad.docente_id = :docente_id
          AND ad.oferta_asignatura_id = :oferta_id
          AND ad.activo = true
          AND ad.eliminado_en IS NULL
        LIMIT 1
    """), {"docente_id": docente_id, "oferta_id": oferta_id}).first()

    if not asignacion:
        raise ValueError("No tienes asignada esta asignatura o la oferta no existe.")

    # Datos de la oferta
    oferta_row = db.execute(text("""
        SELECT
            oa.id                   AS oferta_id,
            a.id                    AS asignatura_id,
            a.codigo                AS asignatura_codigo,
            a.nombre                AS asignatura_nombre,
            c.id                    AS carrera_id,
            c.codigo                AS carrera_codigo,
            COALESCE(c.nombre, 'Curso libre') AS carrera_nombre,
            f.nombre                AS facultad_nombre,
            pa.nombre               AS periodo_nombre,
            na.nombre               AS nivel_nombre,
            t.nombre                AS turno_nombre,
            g.nombre                AS grupo_nombre
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id
        JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
            AND pa.eliminado_en IS NULL
            AND pa.actual = true
            AND pa.activo = true
        LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
        WHERE oa.id = :oferta_id
    """), {"oferta_id": oferta_id}).mappings().first()

    if not oferta_row:
        raise ValueError("La oferta especificada no existe.")

    # Horarios de la oferta
    h_rows = db.execute(text("""
        SELECT id, dia_semana, hora_inicio, hora_fin
        FROM sgetecba.horario_clases
        WHERE oferta_asignatura_id = :oid
          AND eliminado_en IS NULL
          AND activo = true
        ORDER BY dia_semana, hora_inicio
    """), {"oid": oferta_id}).mappings().all()
    horarios = [
        HorarioSimple(
            id=hr["id"],
            dia_semana=hr["dia_semana"],
            hora_inicio=hr["hora_inicio"],
            hora_fin=hr["hora_fin"],
            aula=None,
        )
        for hr in h_rows
    ]

    # Estudiantes inscritos
    est_rows = db.execute(text("""
        SELECT
            e.id                                    AS estudiante_id,
            e.cedula_identidad,
            e.codigo_estudiante,
            COALESCE(e.nombre_completo, CONCAT(e.nombres, ' ', e.apellido_paterno, ' ', COALESCE(e.apellido_materno, ''))) AS nombre_completo,
            e.nombres,
            e.apellido_paterno,
            e.apellido_materno,
            e.correo,
            e.phone                                 AS telefono,
            ee.nombre                               AS estado_estudiante,
            ei.nombre                               AS estado_inscripcion,
            TO_CHAR(i.creado_en, 'YYYY-MM-DD')      AS fecha_inscripcion
        FROM sgetecba.inscripciones i
        JOIN sgetecba.estudiantes e ON e.id = i.estudiante_id AND e.eliminado_en IS NULL
        LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
        WHERE i.oferta_asignatura_id = :oferta_id
          AND i.eliminado_en IS NULL
          AND i.activo = true
        ORDER BY nombre_completo ASC
    """), {"oferta_id": oferta_id}).mappings().all()

    estudiantes = [
        EstudianteOfertaDocente(
            estudiante_id=r["estudiante_id"],
            cedula_identidad=r.get("cedula_identidad"),
            codigo_estudiante=r.get("codigo_estudiante"),
            nombre_completo=r["nombre_completo"],
            nombres=r.get("nombres"),
            apellido_paterno=r.get("apellido_paterno"),
            apellido_materno=r.get("apellido_materno"),
            correo=r.get("correo"),
            telefono=r.get("telefono"),
            estado_estudiante=r.get("estado_estudiante"),
            estado_inscripcion=r.get("estado_inscripcion"),
            fecha_inscripcion=r.get("fecha_inscripcion"),
        )
        for r in est_rows
    ]

    return DetalleOfertaDocente(
        oferta_id=oferta_id,
        asignatura_id=oferta_row["asignatura_id"],
        asignatura_codigo=oferta_row.get("asignatura_codigo"),
        asignatura_nombre=oferta_row["asignatura_nombre"],
        carrera_id=oferta_row.get("carrera_id"),
        carrera_codigo=oferta_row.get("carrera_codigo"),
        carrera_nombre=oferta_row["carrera_nombre"],
        facultad_nombre=oferta_row.get("facultad_nombre"),
        periodo_nombre=oferta_row.get("periodo_nombre"),
        nivel_nombre=oferta_row.get("nivel_nombre"),
        turno_nombre=oferta_row.get("turno_nombre"),
        grupo_nombre=oferta_row.get("grupo_nombre"),
        horarios=horarios,
        total_estudiantes=len(estudiantes),
        estudiantes=estudiantes,
    )


def _obtener_o_crear_clase_planificada(
    db: Session,
    oferta_asignatura_id: int,
    asignacion_docente_id: int,
    fecha: date,
    hora_inicio,
    hora_fin,
) -> int:
    existente = db.execute(text("""
        SELECT id, eliminado_en
        FROM sgetecba.clases_planificadas
        WHERE oferta_asignatura_id = :oid
          AND fecha_planificada = :fecha
          AND hora_inicio = :hi
        LIMIT 1
    """), {
        "oid": oferta_asignatura_id,
        "fecha": fecha,
        "hi": hora_inicio,
    }).first()

    if existente:
        if existente[1] is not None:
            db.execute(text("""
                UPDATE sgetecba.clases_planificadas
                SET eliminado_en = NULL,
                    activo = true,
                    estado = 'PROGRAMADA',
                    asignacion_docente_id = :aid,
                    hora_fin = :hf
                WHERE id = :id
            """), {"aid": asignacion_docente_id, "hf": hora_fin, "id": existente[0]})
        return existente[0]

    row = db.execute(text("""
        INSERT INTO sgetecba.clases_planificadas
            (oferta_asignatura_id, asignacion_docente_id, fecha_planificada,
             hora_inicio, hora_fin, estado, activo)
        VALUES
            (:oid, :aid, :fecha, :hi, :hf, 'PROGRAMADA', true)
        RETURNING id
    """), {
        "oid": oferta_asignatura_id,
        "aid": asignacion_docente_id,
        "fecha": fecha,
        "hi": hora_inicio,
        "hf": hora_fin,
    }).first()
    return row[0]


def crear_horario_y_sesiones(
    db: Session, usuario_id: int, payload: HorarioOfertaCreate
) -> HorarioOfertaOut:
    docente_id = _get_docente_id(db, usuario_id)

    # Validar dias_semana antes de tocar la BD
    dias_vistos: set[int] = set()
    for h in payload.horarios:
        if h.dia_semana not in DIAS_VALIDOS:
            raise ValueError(
                f"dia_semana={h.dia_semana} inválido. Use 1=lunes … 7=domingo (isoweekday)."
            )
        if h.dia_semana in dias_vistos:
            raise ValueError(
                f"dia_semana={h.dia_semana} aparece más de una vez en el payload. "
                "Cada día debe aparecer una sola vez."
            )
        dias_vistos.add(h.dia_semana)

    asignacion = db.execute(text("""
        SELECT id FROM sgetecba.asignaciones_docente
        WHERE docente_id = :did AND oferta_asignatura_id = :oid
          AND activo = true AND eliminado_en IS NULL
        LIMIT 1
    """), {"did": docente_id, "oid": payload.oferta_asignatura_id}).first()

    if not asignacion:
        raise ValueError("No tienes asignación activa para esta oferta.")

    asignacion_id = asignacion[0]

    periodo = db.execute(text("""
        SELECT pa.fecha_inicio, pa.fecha_fin
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
        WHERE oa.id = :oid AND oa.eliminado_en IS NULL
        LIMIT 1
    """), {"oid": payload.oferta_asignatura_id}).first()

    if not periodo or not periodo[0] or not periodo[1]:
        raise ValueError("La oferta no tiene periodo académico con fechas definidas.")

    fecha_inicio: date = periodo[0]
    fecha_fin: date = periodo[1]

    if fecha_inicio > fecha_fin:
        raise ValueError(
            f"El periodo académico tiene fechas inconsistentes: "
            f"inicio={fecha_inicio} > fin={fecha_fin}."
        )

    sesiones_con_asistencia = db.execute(text("""
        SELECT COUNT(*)
        FROM sgetecba.sesiones_asistencia sa
        JOIN sgetecba.detalle_asistencia da ON da.sesion_asistencia_id = sa.id
            AND da.eliminado_en IS NULL
        WHERE sa.asignacion_docente_id = :aid
          AND sa.eliminado_en IS NULL
    """), {"aid": asignacion_id}).scalar() or 0

    if sesiones_con_asistencia > 0:
        raise ValueError(
            f"No se puede redefinir el horario: ya existen {sesiones_con_asistencia} "
            "registros de asistencia en sesiones de esta asignación."
        )

    try:
        db.execute(text("""
            UPDATE sgetecba.horario_clases
            SET eliminado_en = now(), activo = false
            WHERE asignacion_docente_id = :aid AND eliminado_en IS NULL
        """), {"aid": asignacion_id})

        db.execute(text("""
            UPDATE sgetecba.sesiones_asistencia
            SET eliminado_en = now()
            WHERE asignacion_docente_id = :aid AND eliminado_en IS NULL
        """), {"aid": asignacion_id})

        horarios_out: list[HorarioClaseOut] = []
        dias: list[int] = []
        horarios_por_dia: dict[int, tuple] = {}

        for h in payload.horarios:
            row = db.execute(text("""
                INSERT INTO sgetecba.horario_clases
                    (oferta_asignatura_id, asignacion_docente_id, dia_semana, hora_inicio, hora_fin, activo)
                VALUES
                    (:oid, :aid, :dia, :hi, :hf, true)
                RETURNING id
            """), {
                "oid": payload.oferta_asignatura_id,
                "aid": asignacion_id,
                "dia": h.dia_semana,
                "hi": h.hora_inicio,
                "hf": h.hora_fin,
            }).first()
            horarios_out.append(HorarioClaseOut(
                id=row[0],
                dia_semana=h.dia_semana,
                hora_inicio=h.hora_inicio,
                hora_fin=h.hora_fin,
            ))
            dias.append(h.dia_semana)
            horarios_por_dia[h.dia_semana] = (h.hora_inicio, h.hora_fin)

        fechas = _generar_fechas(fecha_inicio, fecha_fin, dias)
        sesiones_out: list[SesionOut] = []

        for i, f in enumerate(fechas):
            dia = f.isoweekday()
            hora_inicio_clase, hora_fin_clase = horarios_por_dia[dia]

            clase_id = _obtener_o_crear_clase_planificada(
                db,
                oferta_asignatura_id=payload.oferta_asignatura_id,
                asignacion_docente_id=asignacion_id,
                fecha=f,
                hora_inicio=hora_inicio_clase,
                hora_fin=hora_fin_clase,
            )

            row = db.execute(text("""
                INSERT INTO sgetecba.sesiones_asistencia
                    (oferta_asignatura_id, asignacion_docente_id, fecha_clase,
                     estado_sesion, hora_inicio, hora_fin, clase_planificada_id)
                VALUES
                    (:oid, :aid, :fecha, 'PROGRAMADA', :hi, :hf, :clase_id)
                RETURNING id
            """), {
                "oid": payload.oferta_asignatura_id,
                "aid": asignacion_id,
                "fecha": f,
                "hi": hora_inicio_clase,
                "hf": hora_fin_clase,
                "clase_id": clase_id,
            }).first()
            sesiones_out.append(SesionOut(id=row[0], fecha_clase=f, estado_sesion="PROGRAMADA"))

            if (i + 1) % FLUSH_CADA == 0:
                db.flush()

        meta = db.execute(text("""
            SELECT a.nombre, c.nombre
            FROM sgetecba.ofertas_asignaturas oa
            JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
            JOIN sgetecba.carreras c ON c.id = oa.carrera_id
            WHERE oa.id = :oid
            LIMIT 1
        """), {"oid": payload.oferta_asignatura_id}).first()

        db.commit()

    except Exception:
        db.rollback()
        raise

    return HorarioOfertaOut(
        oferta_asignatura_id=payload.oferta_asignatura_id,
        asignatura_nombre=meta[0] if meta else "",
        carrera_nombre=meta[1] if meta else "",
        horarios=horarios_out,
        sesiones=sesiones_out,
    )


def get_horario_docente(db: Session, usuario_id: int) -> list[HorarioOfertaOut]:
    docente_id = _get_docente_id(db, usuario_id)

    asignaciones = db.execute(text("""
        SELECT ad.id, ad.oferta_asignatura_id, a.nombre, COALESCE(c.nombre, 'Curso libre')
        FROM sgetecba.asignaciones_docente ad
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = ad.oferta_asignatura_id
            AND oa.eliminado_en IS NULL
        JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
            AND pa.eliminado_en IS NULL
            AND pa.actual = true
            AND pa.activo = true
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        WHERE ad.docente_id = :did AND ad.activo = true AND ad.eliminado_en IS NULL
    """), {"did": docente_id}).all()

    resultado = []
    for asig in asignaciones:
        horarios = db.execute(text("""
            SELECT id, dia_semana, hora_inicio, hora_fin
            FROM sgetecba.horario_clases
            WHERE asignacion_docente_id = :aid
              AND activo = true
              AND eliminado_en IS NULL
            ORDER BY dia_semana, hora_inicio
        """), {"aid": asig[0]}).all()

        sesiones = db.execute(text("""
            SELECT id, fecha_clase, estado_sesion
            FROM sgetecba.sesiones_asistencia
            WHERE asignacion_docente_id = :aid AND eliminado_en IS NULL
            ORDER BY fecha_clase
        """), {"aid": asig[0]}).all()

        resultado.append(HorarioOfertaOut(
            oferta_asignatura_id=asig[1],
            asignatura_nombre=asig[2],
            carrera_nombre=asig[3],
            horarios=[HorarioClaseOut(id=h[0], dia_semana=h[1], hora_inicio=h[2], hora_fin=h[3]) for h in horarios],
            sesiones=[SesionOut(id=s[0], fecha_clase=s[1], estado_sesion=s[2]) for s in sesiones],
        ))

    return resultado


def eliminar_horario_docente(db: Session, usuario_id: int, asignacion_id: int) -> None:
    docente_id = _get_docente_id(db, usuario_id)

    asig = db.execute(text("""
        SELECT id FROM sgetecba.asignaciones_docente
        WHERE id = :aid AND docente_id = :did AND eliminado_en IS NULL
    """), {"aid": asignacion_id, "did": docente_id}).first()

    if not asig:
        raise ValueError("Asignación no encontrada o no te pertenece.")

    con_asistencia = db.execute(text("""
        SELECT COUNT(*)
        FROM sgetecba.sesiones_asistencia sa
        JOIN sgetecba.detalle_asistencia da ON da.sesion_asistencia_id = sa.id
            AND da.eliminado_en IS NULL
        WHERE sa.asignacion_docente_id = :aid AND sa.eliminado_en IS NULL
    """), {"aid": asignacion_id}).scalar() or 0

    if con_asistencia > 0:
        raise ValueError(
            f"No se puede eliminar el horario: {con_asistencia} sesión/es ya tienen "
            "asistencia registrada. Contactá al administrador para hacer cambios."
        )

    db.execute(text("""
        UPDATE sgetecba.sesiones_asistencia
        SET eliminado_en = now()
        WHERE asignacion_docente_id = :aid AND eliminado_en IS NULL
    """), {"aid": asignacion_id})

    db.execute(text("""
        UPDATE sgetecba.horario_clases
        SET eliminado_en = now(), activo = false
        WHERE asignacion_docente_id = :aid AND eliminado_en IS NULL
    """), {"aid": asignacion_id})

    db.commit()


def get_ofertas_disponibles(db: Session, usuario_id: int) -> list[OfertaDisponible]:
    docente_id = _get_docente_id(db, usuario_id)
    rows = db.execute(text("""
        SELECT
            oa.id                             AS oferta_id,
            a.nombre                          AS asignatura_nombre,
            COALESCE(c.nombre, 'Curso libre') AS carrera_nombre,
            pa.nombre                         AS periodo_nombre,
            pa.fecha_inicio,
            pa.fecha_fin,
            t.nombre                          AS turno_nombre,
            na.nombre                         AS nivel_nombre,
            g.nombre                          AS grupo_nombre
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id AND a.eliminado_en IS NULL
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id AND c.eliminado_en IS NULL
        JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
            AND pa.eliminado_en IS NULL
            AND pa.actual = true
            AND pa.activo = true
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
        LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
        WHERE oa.activo = true AND oa.eliminado_en IS NULL
          AND NOT EXISTS (
              SELECT 1 FROM sgetecba.asignaciones_docente ad
              WHERE ad.docente_id = :docente_id
                AND ad.oferta_asignatura_id = oa.id
                AND ad.eliminado_en IS NULL
          )
        ORDER BY pa.nombre, c.nombre NULLS LAST, a.nombre
    """), {"docente_id": docente_id}).mappings().all()

    return [OfertaDisponible(**dict(r)) for r in rows]


def asignarse_a_oferta(db: Session, usuario_id: int, oferta_asignatura_id: int) -> dict:
    docente_id = _get_docente_id(db, usuario_id)

    oferta = db.execute(text("""
        SELECT 1
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
            AND pa.eliminado_en IS NULL
            AND pa.actual = true
            AND pa.activo = true
        WHERE oa.id = :oid AND oa.activo = true AND oa.eliminado_en IS NULL
    """), {"oid": oferta_asignatura_id}).first()

    if not oferta:
        raise ValueError("La oferta no existe o no está activa.")

    existing = db.execute(text("""
        SELECT id FROM sgetecba.asignaciones_docente
        WHERE docente_id = :did AND oferta_asignatura_id = :oid AND eliminado_en IS NULL
    """), {"did": docente_id, "oid": oferta_asignatura_id}).first()

    if existing:
        raise ValueError("Ya estás asignado a esta materia.")

    row = db.execute(text("""
        INSERT INTO sgetecba.asignaciones_docente (docente_id, oferta_asignatura_id, activo)
        VALUES (:did, :oid, true)
        RETURNING id
    """), {"did": docente_id, "oid": oferta_asignatura_id}).first()

    db.commit()
    return {"ok": True, "asignacion_id": row[0]}


def divorciarse_de_oferta(db: Session, usuario_id: int, asignacion_id: int) -> None:
    docente_id = _get_docente_id(db, usuario_id)

    asig = db.execute(text("""
        SELECT id FROM sgetecba.asignaciones_docente
        WHERE id = :aid AND docente_id = :did AND eliminado_en IS NULL
    """), {"aid": asignacion_id, "did": docente_id}).first()

    if not asig:
        raise ValueError("Asignación no encontrada o no te pertenece.")

    tiene_horario = db.execute(text("""
        SELECT COUNT(*) FROM sgetecba.horario_clases
        WHERE asignacion_docente_id = :aid AND eliminado_en IS NULL
    """), {"aid": asignacion_id}).scalar() or 0

    if tiene_horario > 0:
        raise ValueError(
            "No puedes dejar esta materia porque ya tiene sesiones programadas. "
            "Contacta al administrador si necesitas hacer cambios."
        )

    db.execute(text("""
        UPDATE sgetecba.asignaciones_docente
        SET eliminado_en = now(), activo = false
        WHERE id = :aid
    """), {"aid": asignacion_id})

    db.commit()