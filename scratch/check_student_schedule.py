from sqlalchemy import text
from app.core.database import engine

with engine.connect() as conn:
    print('=== DETALLE ESTUDIANTE 7679 ===')
    q_est = conn.execute(text("""
        SELECT e.id, e.nombre_completo, e.codigo_estudiante, e.cedula_identidad,
               c.nombre as carrera, f.nombre as facultad,
               p.id as periodo_id, p.nombre as periodo_nombre,
               t.nombre as turno, g.nombre as grupo
        FROM sgetecba.estudiantes e
        LEFT JOIN sgetecba.matriculaciones m ON m.estudiante_id = e.id AND m.activo = TRUE
        LEFT JOIN sgetecba.carreras c ON c.id = COALESCE(m.carrera_id, e.carrera_id)
        LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id
        LEFT JOIN sgetecba.periodos_academicos p ON p.id = m.periodo_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = m.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = m.grupo_id
        WHERE e.id = 7679
    """)).mappings().first()
    print("Estudiante:", dict(q_est) if q_est else "No encontrado")

    print('\n=== HORARIOS DEL ESTUDIANTE 7679 ===')
    q_hor = conn.execute(text("""
        SELECT 
            i.id as inscripcion_id,
            oa.id as oferta_id,
            a.id as asignatura_id,
            a.codigo as asignatura_codigo,
            a.nombre as asignatura_nombre,
            c.nombre as carrera_nombre,
            p.id as periodo_id,
            p.nombre as periodo_nombre,
            t.nombre as turno_nombre,
            g.nombre as grupo_nombre,
            hc.id as horario_id,
            hc.dia_semana,
            hc.hora_inicio,
            hc.hora_fin,
            d.id as docente_id,
            COALESCE(TRIM(CONCAT(d.nombres, ' ', d.apellidos)), '') as docente_nombre
        FROM sgetecba.inscripciones i
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.periodos_academicos p ON p.id = oa.periodo_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
        LEFT JOIN sgetecba.horario_clases hc ON hc.oferta_asignatura_id = oa.id AND hc.activo = TRUE AND hc.eliminado_en IS NULL
        LEFT JOIN sgetecba.asignaciones_docente ad ON (
            (hc.asignacion_docente_id IS NOT NULL AND ad.id = hc.asignacion_docente_id)
            OR
            (hc.asignacion_docente_id IS NULL AND ad.oferta_asignatura_id = oa.id AND ad.activo = TRUE AND ad.eliminado_en IS NULL)
        )
        LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
        WHERE i.estudiante_id = 7679
          AND i.activo = TRUE
          AND i.eliminado_en IS NULL
        ORDER BY hc.dia_semana, hc.hora_inicio
    """)).mappings().all()
    for row in q_hor:
        print(dict(row))
