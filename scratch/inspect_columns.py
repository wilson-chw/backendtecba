import json

with open('db_report_data.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

print("DETALLES DE COLUMNAS DE TABLAS PRINCIPALES:\n")
sample_tables = [
    "estudiantes", "inscripciones", "matriculaciones", "ofertas_asignaturas",
    "asignaturas", "carreras", "docentes", "sesiones_asistencia",
    "turnos_caja", "pagos_estudiante", "usuarios", "roles"
]

for t in sample_tables:
    if t in data:
        cols = [f"{c['name']} ({c['type']})" for c in data[t]['columns']]
        fks = [f"{fk['constrained_columns']} -> {fk['referred_table']}.{fk['referred_columns']}" for fk in data[t]['fks']]
        print(f"=== TABLA: {t} (Filas: {data[t]['count']}) ===")
        print(f"PK: {data[t]['pk']}")
        print(f"FKs: {fks}")
        print(f"Columnas ({len(cols)}): {', '.join(cols[:15])}...")
        print()
