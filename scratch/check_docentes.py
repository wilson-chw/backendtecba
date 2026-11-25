from sqlalchemy import text
from app.core.database import engine

with engine.connect() as conn:
    print('\n=== ESTUDIANTES INSCRITOS EN ESTAS OFERTAS ===')
    q_est = conn.execute(text("""
        SELECT i.estudiante_id, e.nombre_completo, i.oferta_asignatura_id, a.nombre as materia,
               d.nombres as doc_nombres, d.apellidos as doc_apellidos,
               hc.dia_semana, hc.hora_inicio, hc.hora_fin
        FROM sgetecba.inscripciones i
        JOIN sgetecba.estudiantes e ON e.id = i.estudiante_id
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        JOIN sgetecba.asignaciones_docente ad ON ad.oferta_asignatura_id = oa.id AND ad.activo = TRUE
        JOIN sgetecba.docentes d ON d.id = ad.docente_id
        LEFT JOIN sgetecba.horario_clases hc ON hc.oferta_asignatura_id = oa.id AND hc.activo = TRUE
        WHERE i.activo = TRUE
        ORDER BY i.estudiante_id
        LIMIT 10
    """)).mappings().all()
    for r in q_est:
        print(dict(r))
