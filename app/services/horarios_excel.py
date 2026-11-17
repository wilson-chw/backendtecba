from __future__ import annotations

import io
import re
import unicodedata
from datetime import time, datetime
from typing import Any, Generator

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import text
from sqlalchemy.orm import Session

_NARANJA = "DC661F"
_FILL_HEADER = PatternFill("solid", fgColor=_NARANJA)
_FONT_HEADER = Font(bold=True, color="FFFFFF", size=10)
_FONT_BODY = Font(size=10)
_FILL_EXISTENTE = PatternFill("solid", fgColor="F0FDF4") # Verde suave para materias que ya tienen horario
_BORDER = Border(
    left=Side(style="thin", color="E2E8F0"),
    right=Side(style="thin", color="E2E8F0"),
    top=Side(style="thin", color="E2E8F0"),
    bottom=Side(style="thin", color="E2E8F0"),
)

DIAS_MAP: dict[str, int] = {
    "lunes": 1, "lun": 1, "1": 1,
    "martes": 2, "mar": 2, "2": 2,
    "miercoles": 3, "mie": 3, "miércoles": 3, "3": 3,
    "jueves": 4, "jue": 4, "4": 4,
    "viernes": 5, "vie": 5, "5": 5,
    "sabado": 6, "sab": 6, "sábado": 6, "6": 6,
    "domingo": 7, "dom": 7, "7": 7,
}

DIAS_TEXT: dict[int, str] = {
    1: "Lunes",
    2: "Martes",
    3: "Miércoles",
    4: "Jueves",
    5: "Viernes",
    6: "Sábado",
    7: "Domingo",
}

COLUMNAS_HORARIO: list[tuple[str, str, int]] = [
    ("carrera", "Carrera", 28),
    ("nivel", "Semestre / Año", 18),
    ("turno", "Turno", 14),
    ("grupo", "Grupo", 10),
    ("codigo_asignatura", "Código Asignatura", 18),
    ("asignatura", "Nombre de Asignatura", 32),
    ("dia", "Día (Lunes-Sábado)", 16),
    ("hora_inicio", "Hora Inicio (HH:MM)", 18),
    ("hora_fin", "Hora Fin (HH:MM)", 18),
    ("ci_docente", "CI Docente (Opcional)", 18),
    ("docente", "Nombre Docente (Referencia)", 26),
]


def _norm(value: Any) -> str:
    text_value = "" if value is None else str(value).strip()
    text_value = unicodedata.normalize("NFKD", text_value)
    text_value = "".join(ch for ch in text_value if not unicodedata.combining(ch))
    text_value = re.sub(r"[^a-z0-9]+", " ", text_value.lower())
    return re.sub(r"\s+", " ", text_value).strip()


def _parse_time_str(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, time):
        return val.strftime("%H:%M")
    if isinstance(val, datetime):
        return val.time().strftime("%H:%M")
    s = str(val).strip()
    match = re.search(r"(\d{1,2}):(\d{2})", s)
    if match:
        hh = int(match.group(1))
        mm = int(match.group(2))
        return f"{hh:02d}:{mm:02d}"
    return None


def exportar_plantilla_horarios(
    db: Session,
    periodo_academico_id: int,
    carrera_id: int | None = None,
    turno_id: int | None = None,
) -> bytes:
    """
    Genera un archivo Excel con los horarios ya registrados en el período y carrera,
    más las materias del pensum que aún no tienen horario configurado.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Horarios"

    # Encabezados
    for col_idx, (_, label, width) in enumerate(COLUMNAS_HORARIO, start=1):
        cell = ws.cell(row=1, column=col_idx, value=label)
        cell.fill = _FILL_HEADER
        cell.font = _FONT_HEADER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        col_letter = get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = width

    ws.row_dimensions[1].height = 28

    # 1. Obtener horarios ya existentes
    query_existentes = """
        SELECT
            c.id AS carrera_id,
            c.nombre AS carrera_nombre,
            na.id AS nivel_id,
            COALESCE(na.nombre, 'General') AS nivel_nombre,
            t.id AS turno_id,
            COALESCE(t.nombre, 'Mañana') AS turno_nombre,
            g.id AS grupo_id,
            COALESCE(g.nombre, 'A') AS grupo_nombre,
            COALESCE(pen.codigo_en_carrera, a.codigo, '') AS codigo_asignatura,
            a.id AS asignatura_id,
            a.nombre AS asignatura_nombre,
            hc.dia_semana,
            CAST(hc.hora_inicio AS TEXT) AS hora_inicio,
            CAST(hc.hora_fin AS TEXT) AS hora_fin,
            d.cedula_identidad AS ci_docente,
            d.nombres || ' ' || d.apellidos AS docente_nombre
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
        LEFT JOIN (
            SELECT DISTINCT ON (asignatura_id, carrera_id) asignatura_id, carrera_id, codigo_en_carrera
            FROM sgetecba.pensum WHERE eliminado_en IS NULL
            ORDER BY asignatura_id, carrera_id
        ) pen ON pen.asignatura_id = oa.asignatura_id AND pen.carrera_id = oa.carrera_id
        LEFT JOIN sgetecba.horario_clases hc ON hc.oferta_asignatura_id = oa.id AND hc.activo = true AND hc.eliminado_en IS NULL
        LEFT JOIN sgetecba.asignaciones_docente ad ON ad.oferta_asignatura_id = oa.id AND ad.activo = true AND ad.eliminado_en IS NULL
        LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
        WHERE oa.periodo_academico_id = :pid
          AND oa.eliminado_en IS NULL
    """
    params: dict[str, Any] = {"pid": periodo_academico_id}
    if carrera_id:
        query_existentes += " AND oa.carrera_id = :cid"
        params["cid"] = carrera_id
    if turno_id:
        query_existentes += " AND oa.turno_id = :tid"
        params["tid"] = turno_id

    query_existentes += " ORDER BY na.id NULLS LAST, c.nombre, a.nombre, hc.dia_semana, hc.hora_inicio"
    filas_existentes = db.execute(text(query_existentes), params).mappings().all()

    current_row = 2
    materias_con_horario_ids: set[int] = set()

    for r in filas_existentes:
        # Solo exportar filas que realmente tengan un horario asignado
        if r["dia_semana"] is None:
            continue

        dia_nombre = DIAS_TEXT.get(int(r["dia_semana"])) or ""
        h_ini = _parse_time_str(r["hora_inicio"]) or ""
        h_fin = _parse_time_str(r["hora_fin"]) or ""
        materias_con_horario_ids.add(int(r["asignatura_id"]))

        vals = [
            r["carrera_nombre"],
            r["nivel_nombre"],
            r["turno_nombre"] or "Mañana",
            r["grupo_nombre"] or "A",
            r["codigo_asignatura"],
            r["asignatura_nombre"],
            dia_nombre,
            h_ini,
            h_fin,
            r["ci_docente"] or "",
            r["docente_nombre"] or "",
        ]
        for col_idx, val in enumerate(vals, start=1):
            cell = ws.cell(row=current_row, column=col_idx, value=val)
            cell.font = _FONT_BODY
            cell.border = _BORDER
            cell.fill = _FILL_EXISTENTE
        current_row += 1

    # 2. Agregar materias del Pensum que aún NO tienen horario para que el usuario las complete fácilmente
    if carrera_id:
        # Obtener la malla configurada en el período o la malla activa
        malla_periodo_id = db.execute(
            text("SELECT malla_id FROM sgetecba.periodos_academicos WHERE id = :pid"),
            {"pid": periodo_academico_id},
        ).scalar()
        if not malla_periodo_id:
            malla_periodo_id = db.execute(
                text("SELECT id FROM sgetecba.mallas_curriculares WHERE activo = true ORDER BY id DESC LIMIT 1")
            ).scalar()

        materias_pensum = db.execute(
            text("""
                SELECT
                    c.nombre AS carrera_nombre,
                    COALESCE(na.nombre, '1er Semestre') AS nivel_nombre,
                    COALESCE(p.codigo_en_carrera, a.codigo, '') AS codigo_asignatura,
                    a.id AS asignatura_id,
                    a.nombre AS asignatura_nombre
                FROM sgetecba.pensum p
                JOIN sgetecba.asignaturas a ON a.id = p.asignatura_id
                JOIN sgetecba.carreras c ON c.id = p.carrera_id
                LEFT JOIN sgetecba.niveles_academicos na ON na.id = p.nivel_academico_id
                WHERE p.carrera_id = :cid
                  AND p.eliminado_en IS NULL
                  AND a.eliminado_en IS NULL
                  AND (
                      p.malla_id = :mid
                      OR p.malla_id IS NULL
                  )
                ORDER BY p.nivel_academico_id NULLS LAST, p.orden NULLS LAST, a.nombre
            """),
            {"cid": carrera_id, "mid": malla_periodo_id},
        ).mappings().all()

        turno_default_nombre = "Mañana"
        if turno_id:
            row_t = db.execute(text("SELECT nombre FROM sgetecba.turnos WHERE id = :id"), {"id": turno_id}).scalar()
            if row_t:
                turno_default_nombre = str(row_t)

        for mp in materias_pensum:
            asig_id = int(mp["asignatura_id"])
            if asig_id in materias_con_horario_ids:
                continue # Ya está agregada arriba

            vals = [
                mp["carrera_nombre"],
                mp["nivel_nombre"],
                "", # Turno vacío por defecto (seleccionable con desplegable)
                "", # Grupo vacío por defecto (seleccionable con desplegable)
                mp["codigo_asignatura"],
                mp["asignatura_nombre"],
                "", # Día vacío para completar (desplegable)
                "", # Hora inicio vacía (desplegable)
                "", # Hora fin vacía (desplegable)
                "", # CI Docente vacío
                "", # Nombre Docente vacío
            ]
            for col_idx, val in enumerate(vals, start=1):
                cell = ws.cell(row=current_row, column=col_idx, value=val)
                cell.font = _FONT_BODY
                cell.border = _BORDER
            current_row += 1

    # 3. Validaciones de Datos desplegables para el usuario
    # Turnos disponibles en desplegable (Columna C)
    turnos_lista = db.execute(text("SELECT nombre FROM sgetecba.turnos WHERE activo = true ORDER BY id")).scalars().all()
    if turnos_lista:
        str_turnos = ",".join(str(t).strip() for t in turnos_lista)
        dv_turno = DataValidation(type="list", formula1=f'"{str_turnos}"', allow_blank=True)
        dv_turno.error = "Seleccione un turno válido de la lista"
        dv_turno.errorTitle = "Turno inválido"
        dv_turno.prompt = "Seleccione el turno"
        dv_turno.promptTitle = "Turno"
        ws.add_data_validation(dv_turno)
        dv_turno.add("C2:C2000")

    # Grupos disponibles en desplegable (Columna D)
    grupos_lista = db.execute(text("SELECT nombre FROM sgetecba.grupos ORDER BY id")).scalars().all()
    if grupos_lista:
        str_grupos = ",".join(str(g).strip() for g in grupos_lista)
        dv_grupo = DataValidation(type="list", formula1=f'"{str_grupos}"', allow_blank=True)
        dv_grupo.error = "Seleccione un grupo de la lista"
        dv_grupo.errorTitle = "Grupo inválido"
        dv_grupo.prompt = "Seleccione el grupo"
        dv_grupo.promptTitle = "Grupo"
        ws.add_data_validation(dv_grupo)
        dv_grupo.add("D2:D2000")

    # Días permitidos en desplegable (Columna G)
    dias_lista = "Lunes,Martes,Miércoles,Jueves,Viernes,Sábado,Domingo"
    dv_dia = DataValidation(type="list", formula1=f'"{dias_lista}"', allow_blank=True)
    dv_dia.error = "Seleccione un día válido (Lunes a Domingo)"
    dv_dia.errorTitle = "Día inválido"
    dv_dia.prompt = "Seleccione el día de clase"
    dv_dia.promptTitle = "Día de la semana"
    ws.add_data_validation(dv_dia)
    dv_dia.add("G2:G2000")

    # Horas institucionales oficiales TECBA (según períodos de turno configurados)
    # Mañana: MAN-1 (08:30-10:00), CONT-1 (08:30-12:30), MAN-2 (10:15-11:45)
    # Tarde:  CONT-2 (14:30-18:30), TAR-01 (15:30-17:00), TAR-2 (17:15-18:45)
    # Noche:  CONT-3 (18:00-22:00), NOC-1 (19:00-20:30), NOC-2 (20:30-22:00)
    horas_inicio_tecba = "08:30,10:15,14:30,15:30,17:15,18:00,19:00,20:30"
    horas_fin_tecba = "10:00,11:45,12:30,17:00,18:30,18:45,20:30,22:00"

    dv_h_ini = DataValidation(type="list", formula1=f'"{horas_inicio_tecba}"', allow_blank=True)
    dv_h_ini.error = "Seleccione una hora de inicio oficial de TECBA"
    dv_h_ini.errorTitle = "Hora Inicio inválida"
    dv_h_ini.prompt = "Seleccione la hora de inicio oficial"
    dv_h_ini.promptTitle = "Hora Inicio"
    ws.add_data_validation(dv_h_ini)
    dv_h_ini.add("H2:H2000")

    dv_h_fin = DataValidation(type="list", formula1=f'"{horas_fin_tecba}"', allow_blank=True)
    dv_h_fin.error = "Seleccione una hora de fin oficial de TECBA"
    dv_h_fin.errorTitle = "Hora Fin inválida"
    dv_h_fin.prompt = "Seleccione la hora de fin oficial"
    dv_h_fin.promptTitle = "Hora Fin"
    ws.add_data_validation(dv_h_fin)
    dv_h_fin.add("I2:I2000")

    # 4. Pestaña de Catálogos (Guía de referencia)
    ws_cat = wb.create_sheet(title="Catalogos_Referencia")
    ws_cat.views.sheetView[0].showGridLines = True

    # Días permitidos
    ws_cat.cell(row=1, column=1, value="DÍAS PERMITIDOS").font = Font(bold=True, color=_NARANJA)
    for idx, d in enumerate(["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"], start=2):
        ws_cat.cell(row=idx, column=1, value=d).font = _FONT_BODY

    # Turnos activos
    turnos_db = db.execute(text("SELECT nombre FROM sgetecba.turnos WHERE activo = true ORDER BY id")).scalars().all()
    ws_cat.cell(row=1, column=3, value="TURNOS DISPONIBLES").font = Font(bold=True, color=_NARANJA)
    for idx, t in enumerate(turnos_db, start=2):
        ws_cat.cell(row=idx, column=3, value=t).font = _FONT_BODY

    # Docentes registrados
    docentes_db = db.execute(
        text("SELECT cedula_identidad, nombres || ' ' || apellidos AS nombre FROM sgetecba.docentes WHERE activo = true ORDER BY apellidos, nombres")
    ).mappings().all()
    ws_cat.cell(row=1, column=5, value="CI DOCENTE").font = Font(bold=True, color=_NARANJA)
    ws_cat.cell(row=1, column=6, value="NOMBRE DOCENTE").font = Font(bold=True, color=_NARANJA)
    for idx, doc in enumerate(docentes_db, start=2):
        ws_cat.cell(row=idx, column=5, value=doc["cedula_identidad"]).font = _FONT_BODY
        ws_cat.cell(row=idx, column=6, value=doc["nombre"]).font = _FONT_BODY

    for col in [1, 3, 5, 6]:
        ws_cat.column_dimensions[get_column_letter(col)].width = 24

    # Períodos y Horarios oficiales TECBA
    ws_cat.cell(row=1, column=8, value="CÓDIGO").font = Font(bold=True, color=_NARANJA)
    ws_cat.cell(row=1, column=9, value="TURNO / PERÍODO").font = Font(bold=True, color=_NARANJA)
    ws_cat.cell(row=1, column=10, value="HORA INICIO").font = Font(bold=True, color=_NARANJA)
    ws_cat.cell(row=1, column=11, value="HORA FIN").font = Font(bold=True, color=_NARANJA)

    periodos_tecba = [
        ("MAN-1", "Periodo 1 Mañana", "08:30", "10:00"),
        ("CONT-1", "Periodo Continua mañana (Enfermería y rayos x)", "08:30", "12:30"),
        ("MAN-2", "Periodo 2 Mañana", "10:15", "11:45"),
        ("CONT-2", "Periodo Continuo Tarde (Enfermería y rayos x)", "14:30", "18:30"),
        ("TAR-01", "Periodo 1 Tarde", "15:30", "17:00"),
        ("TAR-2", "Periodo 2 Tarde", "17:15", "18:45"),
        ("CONT-3", "Periodo Continuo Noche (Enfermería y rayos x)", "18:00", "22:00"),
        ("NOC-1", "Periodo 1 Noche", "19:00", "20:30"),
        ("NOC-2", "Periodo 2 Noche", "20:30", "22:00"),
    ]
    for idx, (cod, nom, hi, hf) in enumerate(periodos_tecba, start=2):
        ws_cat.cell(row=idx, column=8, value=cod).font = _FONT_BODY
        ws_cat.cell(row=idx, column=9, value=nom).font = _FONT_BODY
        ws_cat.cell(row=idx, column=10, value=hi).font = _FONT_BODY
        ws_cat.cell(row=idx, column=11, value=hf).font = _FONT_BODY

    ws_cat.column_dimensions[get_column_letter(8)].width = 14
    ws_cat.column_dimensions[get_column_letter(9)].width = 44
    ws_cat.column_dimensions[get_column_letter(10)].width = 16
    ws_cat.column_dimensions[get_column_letter(11)].width = 16

    ws.views.sheetView[0].showGridLines = True
    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


def importar_horarios_excel_stream(
    db: Session,
    file_bytes: bytes,
    periodo_academico_id: int,
    carrera_id_default: int | None = None,
    limpiar_anteriores: bool = True,
) -> Generator[str, None, None]:
    """
    Procesa el archivo Excel de horarios fila por fila emitiendo NDJSON en streaming.
    Crea las OfertasAsignaturas si no existen y registra/actualiza los HorarioClases.
    """
    import json

    try:
        wb = load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
    except Exception as exc:
        raise ValueError("No se pudo leer el archivo Excel. Asegurate de que sea un .xlsx válido.") from exc

    ws = wb["Horarios"] if "Horarios" in wb.sheetnames else wb.active
    rows_iter = ws.iter_rows(values_only=True)
    header_row = next(rows_iter, None)
    if not header_row:
        raise ValueError("El archivo Excel está vacío o no contiene encabezados.")

    # Mapeo de columnas flexible y robusto (soporta plantilla exacta o variantes)
    col_map: dict[str, int] = {}
    for idx, h in enumerate(header_row):
        if not h:
            continue
        norm_h = _norm(h)
        # 1. Coincidencia exacta con etiquetas estándar de COLUMNAS_HORARIO
        matched = False
        for key, label, _ in COLUMNAS_HORARIO:
            if norm_h == _norm(label) or norm_h == _norm(key):
                col_map[key] = idx
                matched = True
                break
        if matched:
            continue

        # 2. Coincidencia por palabra clave o alias
        if "carrera" in norm_h:
            col_map.setdefault("carrera", idx)
        elif "semestre" in norm_h or "ano" in norm_h or "nivel" in norm_h:
            col_map.setdefault("nivel", idx)
        elif "turno" in norm_h:
            col_map.setdefault("turno", idx)
        elif "grupo" in norm_h:
            col_map.setdefault("grupo", idx)
        elif "codigo" in norm_h or "sigla" in norm_h:
            col_map.setdefault("codigo_asignatura", idx)
        elif "asignatura" in norm_h or "materia" in norm_h:
            col_map.setdefault("asignatura", idx)
        elif "dia" in norm_h:
            col_map.setdefault("dia", idx)
        elif "hora inicio" in norm_h or "inicio" in norm_h:
            col_map.setdefault("hora_inicio", idx)
        elif "hora fin" in norm_h or "fin" in norm_h:
            col_map.setdefault("hora_fin", idx)
        elif "ci" in norm_h or "carnet" in norm_h or "cedula" in norm_h:
            col_map.setdefault("ci_docente", idx)
        elif "docente" in norm_h or "profesor" in norm_h:
            col_map.setdefault("docente", idx)

    # Catálogos de BD
    carreras_db = db.execute(text("SELECT id, nombre, codigo, modalidad_academica_id FROM sgetecba.carreras")).mappings().all()
    map_carreras = {_norm(c["nombre"]): c for c in carreras_db}
    for c in carreras_db:
        if c["codigo"]:
            map_carreras[_norm(c["codigo"])] = c

    turnos_db = db.execute(text("SELECT id, nombre, codigo FROM sgetecba.turnos")).mappings().all()
    map_turnos = {_norm(t["nombre"]): int(t["id"]) for t in turnos_db}
    for t in turnos_db:
        if t["codigo"]:
            map_turnos[_norm(t["codigo"])] = int(t["id"])

    grupos_db = db.execute(text("SELECT id, nombre, codigo FROM sgetecba.grupos")).mappings().all()
    map_grupos = {_norm(g["nombre"]): int(g["id"]) for g in grupos_db}
    for g in grupos_db:
        if g["codigo"]:
            map_grupos[_norm(g["codigo"])] = int(g["id"])

    niveles_db = db.execute(text("SELECT id, nombre, codigo FROM sgetecba.niveles_academicos")).mappings().all()
    map_niveles = {_norm(n["nombre"]): int(n["id"]) for n in niveles_db}
    for n in niveles_db:
        if n["codigo"]:
            map_niveles[_norm(n["codigo"])] = int(n["id"])

    docentes_db = db.execute(text("SELECT id, cedula_identidad FROM sgetecba.docentes WHERE activo = true")).mappings().all()
    map_docentes = {_norm(d["cedula_identidad"]): int(d["id"]) for d in docentes_db}

    # Asignaturas por código y por nombre
    asigs_db = db.execute(text("SELECT id, codigo, nombre FROM sgetecba.asignaturas WHERE eliminado_en IS NULL")).mappings().all()
    map_asigs_cod = {_norm(a["codigo"]): int(a["id"]) for a in asigs_db if a["codigo"]}
    map_asigs_nom = {_norm(a["nombre"]): int(a["id"]) for a in asigs_db}

    filas = [r for r in rows_iter if r and any(cell not in (None, "") for cell in r)]
    total = len(filas)
    yield json.dumps({"tipo": "inicio", "total": total}, ensure_ascii=False) + "\n"

    creados = 0
    actualizados = 0
    omitidos = 0
    errores: list[str] = []
    carreras_limpiadas: set[int] = set()

    def get_val(row: tuple, key: str) -> Any:
        idx = col_map.get(key)
        return row[idx] if idx is not None and idx < len(row) else None

    for prog_idx, (row_idx, row) in enumerate(enumerate(filas, start=2), start=1):
        raw_asig = str(get_val(row, "asignatura") or "").strip()
        raw_cod = str(get_val(row, "codigo_asignatura") or "").strip()
        raw_dia = str(get_val(row, "dia") or "").strip()
        raw_h_ini = _parse_time_str(get_val(row, "hora_inicio"))
        raw_h_fin = _parse_time_str(get_val(row, "hora_fin"))
        raw_carrera = str(get_val(row, "carrera") or "").strip()
        raw_turno = str(get_val(row, "turno") or "").strip()
        raw_grupo = str(get_val(row, "grupo") or "").strip()
        raw_nivel = str(get_val(row, "nivel") or "").strip()
        raw_ci_doc = str(get_val(row, "ci_docente") or "").strip()

        # Si no tiene día ni hora de inicio, es una materia del pensum que no se completó: se omite sin error
        if not raw_dia or not raw_h_ini:
            omitidos += 1
            yield json.dumps({
                "tipo": "progreso",
                "actual": prog_idx,
                "total": total,
                "materia": raw_asig or raw_cod or f"Fila {row_idx}",
                "horario": "Sin horario asignado (omitido)",
                "exito": True,
                "creados": creados,
                "omitidos": omitidos,
            }, ensure_ascii=False) + "\n"
            continue

        try:
            # 1. Resolver Asignatura
            asig_id = None
            if raw_cod:
                asig_id = map_asigs_cod.get(_norm(raw_cod))
            if not asig_id and raw_asig:
                asig_id = map_asigs_nom.get(_norm(raw_asig))
            if not asig_id:
                raise ValueError(f"Asignatura '{raw_asig or raw_cod}' no encontrada en el catálogo.")

            # 2. Resolver Carrera
            carrera_info = None
            if raw_carrera:
                carrera_info = map_carreras.get(_norm(raw_carrera))
            if not carrera_info and carrera_id_default:
                carrera_info = next((c for c in carreras_db if c["id"] == carrera_id_default), None)
            if not carrera_info:
                raise ValueError(f"Carrera '{raw_carrera}' no identificada.")
            carrera_id = int(carrera_info["id"])
            modalidad_id = int(carrera_info["modalidad_academica_id"] or 1)

            # Si está activado limpiar_anteriores, borrar horarios anteriores de esta carrera en este período (una sola vez por carrera)
            if limpiar_anteriores and carrera_id not in carreras_limpiadas:
                db.execute(
                    text("""
                        DELETE FROM sgetecba.horario_clases
                        WHERE oferta_asignatura_id IN (
                            SELECT id FROM sgetecba.ofertas_asignaturas
                            WHERE periodo_academico_id = :pid
                              AND carrera_id = :cid
                        )
                    """),
                    {"pid": periodo_academico_id, "cid": carrera_id},
                )
                db.commit()
                carreras_limpiadas.add(carrera_id)

            # 3. Resolver Turno, Grupo, Nivel
            turno_id = map_turnos.get(_norm(raw_turno)) or 1
            grupo_id = map_grupos.get(_norm(raw_grupo)) or 1
            nivel_id = map_niveles.get(_norm(raw_nivel)) or None

            # 4. Resolver Día
            dia_num = DIAS_MAP.get(_norm(raw_dia))
            if not dia_num:
                raise ValueError(f"Día inválido '{raw_dia}'. Use Lunes a Domingo.")

            # 5. Resolver Hora Fin si falta (calcular +2 horas o +90 min si viene vacía)
            if not raw_h_fin:
                hh, mm = map(int, raw_h_ini.split(":"))
                raw_h_fin = f"{(hh + 2) % 24:02d}:{mm:02d}"

            # 6. Buscar o Crear OfertaAsignatura
            oferta_row = db.execute(
                text("""
                    SELECT id FROM sgetecba.ofertas_asignaturas
                    WHERE asignatura_id = :asig_id
                      AND carrera_id = :cid
                      AND periodo_academico_id = :pid
                      AND COALESCE(turno_id, 0) = COALESCE(:tid, 0)
                      AND COALESCE(grupo_id, 0) = COALESCE(:gid, 0)
                      AND eliminado_en IS NULL
                    LIMIT 1
                """),
                {
                    "asig_id": asig_id,
                    "cid": carrera_id,
                    "pid": periodo_academico_id,
                    "tid": turno_id,
                    "gid": grupo_id,
                },
            ).first()

            if oferta_row:
                oferta_id = int(oferta_row[0])
            else:
                ins_oferta = db.execute(
                    text("""
                        INSERT INTO sgetecba.ofertas_asignaturas (
                            asignatura_id, carrera_id, modalidad_academica_id,
                            periodo_academico_id, nivel_academico_id, turno_id, grupo_id, activo
                        )
                        VALUES (:asig_id, :cid, :mid, :pid, :nid, :tid, :gid, true)
                        RETURNING id
                    """),
                    {
                        "asig_id": asig_id,
                        "cid": carrera_id,
                        "mid": modalidad_id,
                        "pid": periodo_academico_id,
                        "nid": nivel_id,
                        "tid": turno_id,
                        "gid": grupo_id,
                    },
                )
                oferta_id = int(ins_oferta.scalar_one())
                db.commit()

            # 7. Asignación Docente (si viene CI)
            asig_doc_id = None
            if raw_ci_doc:
                doc_id = map_docentes.get(_norm(raw_ci_doc))
                if doc_id:
                    # Verificar si ya tiene asignación en esta oferta
                    asig_doc = db.execute(
                        text("""
                            SELECT id FROM sgetecba.asignaciones_docente
                            WHERE oferta_asignatura_id = :oid AND docente_id = :did
                              AND activo = true AND eliminado_en IS NULL
                            LIMIT 1
                        """),
                        {"oid": oferta_id, "did": doc_id},
                    ).first()
                    if asig_doc:
                        asig_doc_id = int(asig_doc[0])
                    else:
                        ins_ad = db.execute(
                            text("""
                                INSERT INTO sgetecba.asignaciones_docente (
                                    oferta_asignatura_id, docente_id, activo, fecha_asignacion
                                )
                                VALUES (:oid, :did, true, CURRENT_DATE)
                                RETURNING id
                            """),
                            {"oid": oferta_id, "did": doc_id},
                        )
                        asig_doc_id = int(ins_ad.scalar_one())
                        db.commit()

            # 8. Insertar o Actualizar HorarioClase
            horario_existente = db.execute(
                text("""
                    SELECT id FROM sgetecba.horario_clases
                    WHERE oferta_asignatura_id = :oid
                      AND dia_semana = :dia
                      AND hora_inicio = CAST(:hi AS TIME)
                      AND eliminado_en IS NULL
                    LIMIT 1
                """),
                {"oid": oferta_id, "dia": dia_num, "hi": raw_h_ini},
            ).first()

            if horario_existente:
                db.execute(
                    text("""
                        UPDATE sgetecba.horario_clases
                        SET hora_fin = CAST(:hf AS TIME),
                            asignacion_docente_id = COALESCE(:aid, asignacion_docente_id),
                            activo = true
                        WHERE id = :hid
                    """),
                    {"hf": raw_h_fin, "aid": asig_doc_id, "hid": horario_existente[0]},
                )
                actualizados += 1
            else:
                db.execute(
                    text("""
                        INSERT INTO sgetecba.horario_clases (
                            oferta_asignatura_id, asignacion_docente_id,
                            dia_semana, hora_inicio, hora_fin, activo
                        )
                        VALUES (:oid, :aid, :dia, CAST(:hi AS TIME), CAST(:hf AS TIME), true)
                    """),
                    {
                        "oid": oferta_id,
                        "aid": asig_doc_id,
                        "dia": dia_num,
                        "hi": raw_h_ini,
                        "hf": raw_h_fin,
                    },
                )
                creados += 1

            db.commit()

            yield json.dumps({
                "tipo": "progreso",
                "actual": prog_idx,
                "total": total,
                "materia": raw_asig or raw_cod,
                "horario": f"{DIAS_TEXT.get(dia_num)} {raw_h_ini}-{raw_h_fin}",
                "exito": True,
                "creados": creados + actualizados,
                "omitidos": omitidos,
            }, ensure_ascii=False) + "\n"

        except Exception as exc:
            db.rollback()
            err_msg = f"Fila {row_idx} ({raw_asig or raw_cod or 'Sin materia'}): {exc}"
            errores.append(err_msg)
            yield json.dumps({
                "tipo": "progreso",
                "actual": prog_idx,
                "total": total,
                "materia": raw_asig or raw_cod or f"Fila {row_idx}",
                "horario": "Error al procesar",
                "exito": False,
                "error": err_msg,
                "creados": creados + actualizados,
                "omitidos": omitidos,
            }, ensure_ascii=False) + "\n"

    resultado_final = {
        "ok": len(errores) == 0,
        "total": total,
        "creados": creados,
        "actualizados": actualizados,
        "omitidos": omitidos,
        "errores": errores[:100],
    }
    yield json.dumps({"tipo": "fin", "resultado": resultado_final}, ensure_ascii=False) + "\n"

