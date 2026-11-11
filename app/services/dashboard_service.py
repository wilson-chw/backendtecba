from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.dashboard import (
    CarreraDashboardItem,
    CarreraMatriculaItem,
    DashboardDocenteResumen,
    DashboardMKTResumen,
    DashboardMKTSeguimientoItem,
    DashboardMKTCarreraItem,
    DashboardResumen,
    DistributionItem,
    MallaVigenteInfo,
    PeriodoActualInfo,
)


def get_dashboard_resumen(db: Session) -> DashboardResumen:

    total_estudiantes = db.execute(
        text("SELECT COUNT(*) FROM sgetecba.estudiantes WHERE eliminado_en IS NULL")
    ).scalar() or 0

    total_estudiantes_activos = db.execute(
        text("SELECT COUNT(*) FROM sgetecba.estudiantes WHERE activo = true AND eliminado_en IS NULL")
    ).scalar() or 0

    total_carreras = db.execute(
        text("SELECT COUNT(*) FROM sgetecba.carreras WHERE eliminado_en IS NULL")
    ).scalar() or 0

    total_asignaturas = db.execute(
        text("SELECT COUNT(*) FROM sgetecba.asignaturas WHERE eliminado_en IS NULL")
    ).scalar() or 0

    total_matriculaciones = db.execute(
        text("SELECT COUNT(*) FROM sgetecba.inscripciones WHERE eliminado_en IS NULL")
    ).scalar() or 0

    total_asistencias = db.execute(
        text("SELECT COUNT(*) FROM sgetecba.detalle_asistencia WHERE eliminado_en IS NULL")
    ).scalar() or 0

    total_matriculas = db.execute(
        text("SELECT COUNT(*) FROM sgetecba.matriculaciones WHERE eliminado_en IS NULL")
    ).scalar() or 0

    total_estudiantes_inscriptos = db.execute(text("""
        SELECT COUNT(DISTINCT m.estudiante_id)
        FROM sgetecba.matriculaciones m
        JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
        WHERE m.eliminado_en IS NULL
    """)).scalar() or 0

    # Malla curricular activa/vigente
    malla_row = db.execute(text("""
        SELECT id, codigo, nombre, resolucion, gestion_inicio, gestion_fin, descripcion
        FROM sgetecba.mallas_curriculares
        WHERE activo = true
        ORDER BY id ASC
        LIMIT 1
    """)).mappings().first()

    malla_vigente: MallaVigenteInfo | None = None
    total_asignaturas_malla = 0
    carreras_malla: list[CarreraDashboardItem] = []

    if malla_row:
        mid = malla_row["id"]
        total_asignaturas_malla = db.execute(
            text("SELECT COUNT(*) FROM sgetecba.pensum WHERE malla_id = :mid AND eliminado_en IS NULL"),
            {"mid": mid},
        ).scalar() or 0

        carreras_rows = db.execute(text("""
            SELECT c.id, c.codigo, c.nombre, c.activo, ma.nombre as modalidad,
                   COUNT(DISTINCT p.id) as total_asignaturas,
                   COUNT(DISTINCT es.id) as total_estudiantes
            FROM sgetecba.carreras c
            LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = c.modalidad_academica_id
            LEFT JOIN sgetecba.pensum p ON p.carrera_id = c.id AND p.malla_id = :mid AND p.eliminado_en IS NULL
            LEFT JOIN sgetecba.estudiante_carreras ec ON ec.carrera_id = c.id AND ec.eliminado_en IS NULL AND ec.activo
            LEFT JOIN sgetecba.estudiantes es ON es.id = ec.estudiante_id AND es.eliminado_en IS NULL
            WHERE c.eliminado_en IS NULL
            GROUP BY c.id, c.codigo, c.nombre, c.activo, ma.nombre
            ORDER BY c.nombre
        """), {"mid": mid}).mappings().all()

        carreras_malla = [
            CarreraDashboardItem(
                id=r["id"],
                codigo=r["codigo"],
                nombre=r["nombre"],
                activo=bool(r["activo"]),
                modalidad=r["modalidad"],
                total_asignaturas=int(r["total_asignaturas"] or 0),
                total_estudiantes=int(r["total_estudiantes"] or 0),
            )
            for r in carreras_rows
        ]

        malla_vigente = MallaVigenteInfo(
            id=malla_row["id"],
            codigo=malla_row["codigo"],
            nombre=malla_row["nombre"],
            resolucion=malla_row["resolucion"],
            gestion_inicio=malla_row["gestion_inicio"],
            gestion_fin=malla_row["gestion_fin"],
            descripcion=malla_row["descripcion"],
            total_asignaturas=total_asignaturas_malla,
            total_carreras=len(carreras_malla),
        )
    else:
        # Fallback sin malla activa
        carreras_rows = db.execute(text("""
            SELECT c.id, c.codigo, c.nombre, c.activo, ma.nombre as modalidad,
                   0 as total_asignaturas,
                   COUNT(DISTINCT es.id) as total_estudiantes
            FROM sgetecba.carreras c
            LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = c.modalidad_academica_id
            LEFT JOIN sgetecba.estudiante_carreras ec ON ec.carrera_id = c.id AND ec.eliminado_en IS NULL AND ec.activo
            LEFT JOIN sgetecba.estudiantes es ON es.id = ec.estudiante_id AND es.eliminado_en IS NULL
            WHERE c.eliminado_en IS NULL
            GROUP BY c.id, c.codigo, c.nombre, c.activo, ma.nombre
            ORDER BY c.nombre
        """)).mappings().all()

        carreras_malla = [
            CarreraDashboardItem(
                id=r["id"],
                codigo=r["codigo"],
                nombre=r["nombre"],
                activo=bool(r["activo"]),
                modalidad=r["modalidad"],
                total_asignaturas=0,
                total_estudiantes=int(r["total_estudiantes"] or 0),
            )
            for r in carreras_rows
        ]

    total_carreras_activas = sum(1 for c in carreras_malla if c.activo)

    # Periodo académico actual
    periodo_row = db.execute(text("""
        SELECT id, codigo, nombre, fecha_inicio, fecha_fin
        FROM sgetecba.periodos_academicos
        WHERE actual = true AND eliminado_en IS NULL
        LIMIT 1
    """)).mappings().first()

    periodo_actual: PeriodoActualInfo | None = None
    if periodo_row:
        periodo_actual = PeriodoActualInfo(
            id=periodo_row["id"],
            codigo=periodo_row["codigo"],
            nombre=periodo_row["nombre"],
            fecha_inicio=str(periodo_row["fecha_inicio"]) if periodo_row["fecha_inicio"] else None,
            fecha_fin=str(periodo_row["fecha_fin"]) if periodo_row["fecha_fin"] else None,
        )

    # Inscriptos reales: se calculan desde las inscripciones vigentes (matriculación
    # actual), no desde estudiante_carreras, que conserva asignaciones históricas.
    estudiantes_por_carrera_rows = db.execute(text("""
        SELECT c.nombre, COUNT(DISTINCT i.estudiante_id) AS total
        FROM sgetecba.carreras c
        JOIN sgetecba.ofertas_asignaturas oa ON oa.carrera_id = c.id
            AND oa.eliminado_en IS NULL
        JOIN sgetecba.inscripciones i ON i.oferta_asignatura_id = oa.id
            AND i.eliminado_en IS NULL
        JOIN sgetecba.estudiantes es ON es.id = i.estudiante_id
            AND es.eliminado_en IS NULL
        WHERE c.eliminado_en IS NULL
        GROUP BY c.id, c.nombre
        ORDER BY c.nombre
    """)).all()

    asistencias_por_estado_rows = db.execute(text("""
        SELECT ea.nombre, COUNT(da.id)
        FROM sgetecba.estados_asistencia ea
        LEFT JOIN sgetecba.detalle_asistencia da ON da.estado_asistencia_id = ea.id
            AND da.eliminado_en IS NULL
        GROUP BY ea.id, ea.nombre
        ORDER BY ea.nombre
    """)).all()

    matriculaciones_por_carrera_rows = db.execute(text("""
        SELECT
            c.id            AS carrera_id,
            c.codigo        AS carrera_codigo,
            c.nombre        AS carrera_nombre,
            ma.nombre       AS modalidad,
            COUNT(DISTINCT m.id)            AS total_matriculas,
            COUNT(DISTINCT m.estudiante_id) AS total_estudiantes,
            COUNT(i.id)                     AS total_materias
        FROM sgetecba.matriculaciones m
        JOIN sgetecba.carreras c ON c.id = m.carrera_id AND c.eliminado_en IS NULL
        JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
        LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = c.modalidad_academica_id
        LEFT JOIN sgetecba.inscripciones i ON i.matriculacion_id = m.id
            AND i.eliminado_en IS NULL
        WHERE m.eliminado_en IS NULL
        GROUP BY c.id, c.codigo, c.nombre, ma.nombre
        ORDER BY total_estudiantes DESC, c.nombre
    """)).mappings().all()

    return DashboardResumen(
        total_estudiantes=total_estudiantes,
        total_estudiantes_activos=total_estudiantes_activos,
        total_carreras=total_carreras,
        total_carreras_activas=total_carreras_activas,
        total_asignaturas=total_asignaturas,
        total_asignaturas_malla=total_asignaturas_malla,
        total_matriculaciones=total_matriculaciones,
        total_matriculas=total_matriculas,
        total_inscripciones=total_matriculaciones,
        total_estudiantes_inscriptos=total_estudiantes_inscriptos,
        total_asistencias=total_asistencias,
        malla_vigente=malla_vigente,
        periodo_actual=periodo_actual,
        carreras_malla=carreras_malla,
        estudiantes_por_carrera=[
            DistributionItem(label=nombre, total=total)
            for nombre, total in estudiantes_por_carrera_rows
        ],
        matriculaciones_por_carrera=[
            CarreraMatriculaItem(
                carrera_id=r["carrera_id"],
                carrera_codigo=r["carrera_codigo"],
                carrera_nombre=r["carrera_nombre"],
                modalidad=r["modalidad"],
                total_matriculas=int(r["total_matriculas"] or 0),
                total_estudiantes=int(r["total_estudiantes"] or 0),
                total_materias=int(r["total_materias"] or 0),
            )
            for r in matriculaciones_por_carrera_rows
        ],
        asistencias_por_estado=[
            DistributionItem(label=nombre, total=total)
            for nombre, total in asistencias_por_estado_rows
        ],
    )


def get_dashboard_docente_resumen(db: Session) -> DashboardDocenteResumen:

    total_asignaturas = db.execute(
        text("SELECT COUNT(*) FROM sgetecba.asignaturas WHERE eliminado_en IS NULL")
    ).scalar() or 0

    total_matriculaciones = db.execute(
        text("SELECT COUNT(*) FROM sgetecba.inscripciones WHERE eliminado_en IS NULL")
    ).scalar() or 0

    total_asistencias = db.execute(
        text("SELECT COUNT(*) FROM sgetecba.detalle_asistencia WHERE eliminado_en IS NULL")
    ).scalar() or 0

    asignaturas_por_carrera_rows = db.execute(text("""
        SELECT c.nombre, COUNT(DISTINCT oa.asignatura_id)
        FROM sgetecba.carreras c
        LEFT JOIN sgetecba.ofertas_asignaturas oa ON oa.carrera_id = c.id
            AND oa.eliminado_en IS NULL
        WHERE c.eliminado_en IS NULL
        GROUP BY c.id, c.nombre
        ORDER BY c.nombre
    """)).all()

    asistencias_por_estado_rows = db.execute(text("""
        SELECT ea.nombre, COUNT(da.id)
        FROM sgetecba.estados_asistencia ea
        LEFT JOIN sgetecba.detalle_asistencia da ON da.estado_asistencia_id = ea.id
            AND da.eliminado_en IS NULL
        GROUP BY ea.id, ea.nombre
        ORDER BY ea.nombre
    """)).all()

    matriculados_por_carrera_rows = db.execute(text("""
        SELECT c.nombre, COUNT(DISTINCT es.id)
        FROM sgetecba.carreras c
        LEFT JOIN sgetecba.estudiante_carreras ec ON ec.carrera_id = c.id
            AND ec.eliminado_en IS NULL AND ec.activo
        LEFT JOIN sgetecba.estudiantes es ON es.id = ec.estudiante_id
            AND es.eliminado_en IS NULL
        WHERE c.eliminado_en IS NULL
        GROUP BY c.id, c.nombre
        ORDER BY c.nombre
    """)).all()

    return DashboardDocenteResumen(
        total_asignaturas=total_asignaturas,
        total_matriculaciones=total_matriculaciones,
        total_asistencias=total_asistencias,
        asignaturas_por_carrera=[
            DistributionItem(label=nombre, total=total)
            for nombre, total in asignaturas_por_carrera_rows
        ],
        asistencias_por_estado=[
            DistributionItem(label=nombre, total=total)
            for nombre, total in asistencias_por_estado_rows
        ],
        matriculados_por_carrera=[
            DistributionItem(label=nombre, total=total)
            for nombre, total in matriculados_por_carrera_rows
        ],
    )


def get_dashboard_mkt_resumen(
    db: Session,
    registrado_por_id: int | None = None,
) -> DashboardMKTResumen:
    filtro = "AND e.registrado_por_id = :registrado_por_id" if registrado_por_id is not None else ""
    params = {"registrado_por_id": registrado_por_id} if registrado_por_id is not None else {}

    base_desde = f"""
        FROM sgetecba.estudiantes e
        LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        LEFT JOIN LATERAL (
            SELECT be.condicion
            FROM sgetecba.becas_estudiante be
            WHERE be.estudiante_id = e.id
              AND be.activo = true
              AND be.eliminado_en IS NULL
            ORDER BY be.id DESC
            LIMIT 1
        ) b ON TRUE
        WHERE e.eliminado_en IS NULL
        {filtro}
    """

    resumen = db.execute(
        text(f"""
            SELECT
                COUNT(*) AS total_preinscritos,
                COUNT(*) FILTER (WHERE ee.codigo = 'INSCRITO') AS total_inscritos,
                COUNT(*) FILTER (WHERE ee.codigo = 'PREINSCRITO') AS total_pendientes,
                COUNT(*) FILTER (WHERE b.condicion IS NULL) AS total_regulares,
                COUNT(*) FILTER (WHERE b.condicion IS NOT NULL) AS total_becados
            {base_desde}
        """),
        params,
    ).mappings().first()

    carreras_rows = db.execute(
        text(f"""
            SELECT
                cp.id AS carrera_id,
                COALESCE(cp.nombre, 'Sin carrera') AS label,
                COUNT(*) AS total
            FROM sgetecba.estudiantes e
            LEFT JOIN sgetecba.carreras cp
                ON cp.id = COALESCE(e.carrera_preinscripcion_id, e.carrera_id)
            WHERE e.eliminado_en IS NULL
            {filtro}
            GROUP BY cp.id, cp.nombre
            ORDER BY total DESC, label
        """),
        params,
    ).mappings().all()

    detalle_rows = db.execute(
        text(f"""
            SELECT
                e.id AS estudiante_id,
                e.nombre_completo,
                e.cedula_identidad,
                e.codigo_estudiante,
                ee.codigo AS estado_codigo,
                ee.nombre AS estado_nombre,
                COALESCE(cp.id, e.carrera_id) AS carrera_preinscripcion_id,
                COALESCE(cp.nombre, 'Sin carrera') AS carrera_preinscripcion,
                CASE
                    WHEN ee.codigo = 'INSCRITO'
                    THEN COALESCE(ec.carrera_id, e.carrera_id)
                END AS carrera_inscripcion_id,
                CASE
                    WHEN ee.codigo = 'INSCRITO'
                    THEN COALESCE(ci.nombre, ca.nombre, 'Sin carrera')
                END AS carrera_inscripcion,
                COALESCE(b.condicion, 'REGULAR') AS condicion_beca,
                e.fecha_inscripcion
            FROM sgetecba.estudiantes e
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            LEFT JOIN sgetecba.carreras cp
                ON cp.id = COALESCE(e.carrera_preinscripcion_id, e.carrera_id)
            LEFT JOIN sgetecba.carreras ca ON ca.id = e.carrera_id
            LEFT JOIN LATERAL (
                SELECT ec.carrera_id
                FROM sgetecba.estudiante_carreras ec
                WHERE ec.estudiante_id = e.id
                  AND ec.eliminado_en IS NULL
                  AND ec.activo = true
                ORDER BY ec.id DESC
                LIMIT 1
            ) ec ON TRUE
            LEFT JOIN sgetecba.carreras ci ON ci.id = ec.carrera_id
            LEFT JOIN LATERAL (
                SELECT be.condicion
                FROM sgetecba.becas_estudiante be
                WHERE be.estudiante_id = e.id
                  AND be.activo = true
                  AND be.eliminado_en IS NULL
                ORDER BY be.id DESC
                LIMIT 1
            ) b ON TRUE
            WHERE e.eliminado_en IS NULL
            {filtro}
            ORDER BY e.nombre_completo ASC, e.id ASC
        """),
        params,
    ).mappings().all()

    return DashboardMKTResumen(
        total_preinscritos=int(resumen["total_preinscritos"] or 0) if resumen else 0,
        total_inscritos=int(resumen["total_inscritos"] or 0) if resumen else 0,
        total_pendientes=int(resumen["total_pendientes"] or 0) if resumen else 0,
        total_regulares=int(resumen["total_regulares"] or 0) if resumen else 0,
        total_becados=int(resumen["total_becados"] or 0) if resumen else 0,
        preinscritos_por_carrera=[
            DashboardMKTCarreraItem(
                carrera_id=int(row["carrera_id"]) if row["carrera_id"] is not None else None,
                label=row["label"],
                total=int(row["total"] or 0),
            )
            for row in carreras_rows
        ],
        estudiantes=[
            DashboardMKTSeguimientoItem(
                estudiante_id=int(row["estudiante_id"]),
                nombre_completo=row["nombre_completo"],
                cedula_identidad=row["cedula_identidad"],
                codigo_estudiante=row["codigo_estudiante"],
                estado_codigo=row["estado_codigo"],
                estado_nombre=row["estado_nombre"],
                carrera_preinscripcion_id=(
                    int(row["carrera_preinscripcion_id"])
                    if row["carrera_preinscripcion_id"] is not None
                    else None
                ),
                carrera_preinscripcion=row["carrera_preinscripcion"],
                carrera_inscripcion_id=(
                    int(row["carrera_inscripcion_id"])
                    if row["carrera_inscripcion_id"] is not None
                    else None
                ),
                carrera_inscripcion=row["carrera_inscripcion"],
                condicion_beca=row["condicion_beca"] or "REGULAR",
                fecha_inscripcion=(row["fecha_inscripcion"].isoformat() if row["fecha_inscripcion"] else None),
            )
            for row in detalle_rows
        ],
    )