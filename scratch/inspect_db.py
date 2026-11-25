from sqlalchemy import text
from app.core.database import engine

with engine.connect() as conn:
    print('--- TABLAS HORARIO / OFERTAS / INSCRIPCIONES ---')
    for table in ['horario_clases', 'asignaciones_docente', 'docentes', 'ofertas_asignaturas', 'inscripciones', 'matriculaciones', 'periodos_academicos', 'periodos_clase', 'turnos', 'grupos']:
        cols = conn.execute(text(f"""
            SELECT column_name, data_type 
            FROM information_schema.columns 
            WHERE table_schema = 'sgetecba' AND table_name = '{table}'
            ORDER BY ordinal_position
        """)).fetchall()
        print(f'{table}:', [c[0] for c in cols])

    print("\n--- SAMPLE DATA FROM HORARIO_CLASES ---")
    hc_sample = conn.execute(text("SELECT * FROM sgetecba.horario_clases LIMIT 5")).fetchall()
    print("horario_clases count:", conn.execute(text("SELECT count(*) FROM sgetecba.horario_clases")).scalar())
    for r in hc_sample:
        print(r)

    print("\n--- SAMPLE DATA FROM ASIGNACIONES_DOCENTE ---")
    ad_count = conn.execute(text("SELECT count(*) FROM sgetecba.asignaciones_docente")).scalar()
    print("asignaciones_docente count:", ad_count)
    for r in conn.execute(text("SELECT * FROM sgetecba.asignaciones_docente LIMIT 5")).fetchall():
        print(r)

    print("\n--- ESTUDIANTES CON INSCRIPCIONES ---")
    est_insc = conn.execute(text("""
        SELECT i.estudiante_id, count(i.id) as total_insc, count(hc.id) as total_horarios
        FROM sgetecba.inscripciones i
        LEFT JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
        LEFT JOIN sgetecba.horario_clases hc ON hc.oferta_asignatura_id = oa.id
        GROUP BY i.estudiante_id
        HAVING count(hc.id) > 0
        LIMIT 5
    """)).fetchall()
    print("Estudiantes con horarios:", est_insc)

    print("\n--- SAMPLE MATRICULACIONES PERIODOS ---")
    mats = conn.execute(text("""
        SELECT m.id, m.estudiante_id, m.carrera_id, m.periodo_academico_id, p.nombre as periodo_nombre
        FROM sgetecba.matriculaciones m
        JOIN sgetecba.periodos_academicos p ON p.id = m.periodo_academico_id
        LIMIT 5
    """)).fetchall()
    for m in mats:
        print(m)
