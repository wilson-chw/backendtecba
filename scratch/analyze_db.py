import json

with open('db_report_data.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

print(f"Total tablas: {len(data)}")

# Categorizar por módulos
categories = {
    "Estudiantes y Matrículas": [
        "estudiantes", "inscripciones", "matriculaciones", "estudiante_facultades",
        "estados_estudiante", "estados_inscripcion", "convalidaciones", "tipos_convalidacion",
        "estados_convalidacion", "estudiantes_requisitos"
    ],
    "Académico y Planificación": [
        "facultades", "carreras", "asignaturas", "planes_estudio", "mallas_curriculares",
        "niveles_academicos", "periodos_academicos", "ofertas_asignaturas",
        "grupos", "turnos", "periodos_clase", "modalidades_academicas",
        "aulas", "clases_planificadas", "horario_clases"
    ],
    "Docentes": [
        "docentes", "asignaciones_docente", "docente_titulos", "docente_experiencia"
    ],
    "Asistencia, Calificaciones y Seguimiento": [
        "sesiones_asistencia", "detalle_asistencia", "estados_asistencia",
        "faltas", "licencias_estudiantes", "abandonos_estudiantes", "motivos_abandono",
        "calificaciones", "evaluaciones", "tipos_evaluacion"
    ],
    "Finanzas, Caja y Pagos": [
        "turnos_caja", "movimientos_caja", "conceptos_pago", "planes_pago",
        "modalidades_pago", "cuotas_plan_pago", "pagos", "comprobantes_pago",
        "estados_pago", "becas", "becas_estudiante", "descuentos"
    ],
    "Seguridad y Usuarios": [
        "usuarios", "roles", "usuario_roles", "permisos", "rol_permisos",
        "auditoria", "bitacora_accesos", "logs_sistema"
    ],
    "Configuración y Parámetros": [
        "parametros_institucionales", "sedes", "requisitos_admision"
    ]
}

categorized = {}
for cat, tbl_list in categories.items():
    categorized[cat] = []
    for t in tbl_list:
        if t in data:
            categorized[cat].append((t, data[t]))

uncategorized = []
all_categorized_tables = {t for sub in categories.values() for t in sub}
for t, val in data.items():
    if t not in all_categorized_tables:
        uncategorized.append((t, val))

if uncategorized:
    categorized["Otras Tablas"] = uncategorized

print("=================================================================")
print("RESUMEN GENERAL DE TABLAS POR MÓDULO")
print("=================================================================")
total_rows = 0
for cat, tbls in categorized.items():
    if not tbls:
        continue
    cat_rows = sum(item[1]['count'] for item in tbls)
    total_rows += cat_rows
    print(f"\n### {cat} (Total tablas: {len(tbls)}, Total filas: {cat_rows})")
    for t_name, info in sorted(tbls, key=lambda x: x[1]['count'], reverse=True):
        pk_str = ", ".join(info['pk']) if info['pk'] else "Sin PK"
        fks_str = ", ".join([f"{fk['constrained_columns']} -> {fk['referred_table']}" for fk in info['fks']])
        if len(fks_str) > 60:
            fks_str = fks_str[:57] + "..."
        print(f"  * {t_name:<30} | Filas: {info['count']:>6} | Cols: {len(info['columns']):>2} | PK: {pk_str} | FKs: {len(info['fks'])}")

print(f"\n>>> TOTAL GENERAL DE REGISTROS EN LA BD: {total_rows} <<<")
