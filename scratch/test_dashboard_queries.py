from app.core.database import engine
from sqlalchemy import text

with engine.connect() as conn:
    print("=== TEST FILTROS ===")
    mods = conn.execute(text("SELECT id, codigo, nombre FROM sgetecba.modalidades_academicas WHERE activo = true ORDER BY id")).mappings().all()
    print("Modalidades:", [dict(m) for m in mods])

    pers = conn.execute(text("""
        SELECT pa.id, pa.codigo, pa.nombre, pa.modalidad_academica_id, pa.actual,
               ma.nombre as modalidad_nombre
        FROM sgetecba.periodos_academicos pa
        LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = pa.modalidad_academica_id
        WHERE pa.activo = true AND pa.eliminado_en IS NULL
        ORDER BY pa.fecha_inicio DESC NULLS LAST, pa.id DESC
    """)).mappings().all()
    print("Periodos:", [dict(p) for p in pers])

    print("\n=== TEST RESUMEN ===")
    # Sin filtros
    q_base = """
        SELECT
            COUNT(DISTINCT m.estudiante_id) as total_inscritos,
            COUNT(DISTINCT m.carrera_id) as total_carreras
        FROM sgetecba.matriculaciones m
        WHERE m.eliminado_en IS NULL AND m.activo = true
    """
    row = conn.execute(text(q_base)).mappings().first()
    print("Total inscritos:", row["total_inscritos"], "Carreras:", row["total_carreras"])

    # Estudiantes por carrera
    q_carr = """
        SELECT c.id as carrera_id, c.nombre as carrera_nombre, COUNT(DISTINCT m.estudiante_id) as total
        FROM sgetecba.carreras c
        JOIN sgetecba.matriculaciones m ON m.carrera_id = c.id AND m.eliminado_en IS NULL AND m.activo = true
        WHERE c.eliminado_en IS NULL
        GROUP BY c.id, c.nombre
        ORDER BY total DESC, c.nombre ASC
    """
    carrs = conn.execute(text(q_carr)).mappings().all()
    print("Carreras:", [dict(c) for c in carrs])

    # Detalle inscritos
    q_est = """
        SELECT 
            e.id as estudiante_id,
            e.nombre_completo,
            e.codigo_estudiante,
            e.cedula_identidad,
            c.nombre as carrera_nombre,
            pa.nombre as periodo_nombre,
            m.numero_matricula,
            m.fecha_matricula
        FROM sgetecba.matriculaciones m
        JOIN sgetecba.estudiantes e ON e.id = m.estudiante_id AND e.eliminado_en IS NULL
        JOIN sgetecba.carreras c ON c.id = m.carrera_id
        JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
        WHERE m.eliminado_en IS NULL AND m.activo = true
        ORDER BY e.nombre_completo ASC
        LIMIT 5
    """
    ests = conn.execute(text(q_est)).mappings().all()
    print("Estudiantes inscritos muestra:", [dict(e) for e in ests])
