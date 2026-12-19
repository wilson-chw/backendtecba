from __future__ import annotations

import io
import json
import re
import unicodedata
from datetime import date, datetime
from typing import Any, Generator

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import from_excel
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.crud.estudiantes_crud import create_estudiante
from app.schemas.estudiantes import EstudianteCreate

# (clave interna, encabezado visible, ancho de columna)
COLUMNAS: list[tuple[str, str, int]] = [
    ("codigo_estudiante", "Código de estudiante", 18),
    ("cedula_identidad", "Cédula de identidad", 18),
    ("emision_ci", "Emisión CI", 12),
    ("extension_ci", "Extensión CI", 12),
    ("nombres", "Nombres", 24),
    ("apellido_paterno", "Apellido paterno", 20),
    ("apellido_materno", "Apellido materno", 20),
    ("genero", "Género", 16),
    ("fecha_nacimiento", "Fecha de nacimiento", 17),
    ("telefono", "Teléfono", 16),
    ("correo", "Correo electrónico", 28),
    ("correo_institucional", "Correo institucional", 30),
    ("direccion", "Dirección", 30),
    ("estado_estudiante", "Estado del estudiante", 18),
    ("carrera", "Carrera", 32),
    ("turno", "Turno", 14),
    ("periodo_ingreso", "Período de ingreso", 24),
    ("tipo_inscripcion", "Tipo de inscripción", 18),
    ("plan_pago", "Plan de pago", 24),
    ("fecha_inscripcion", "Fecha de inscripción", 17),
    ("gestion_ingreso", "Gestión de ingreso", 17),
    ("trabaja", "¿Trabaja?", 10),
    ("lugar_trabajo", "Lugar de trabajo", 24),
    ("horario_trabajo", "Horario de trabajo", 18),
    ("nombre_colegio", "Colegio", 30),
    ("tipo_colegio", "Tipo de colegio", 16),
    ("ciudad_colegio", "Ciudad del colegio", 20),
    ("anio_bachiller", "Año bachiller", 13),
    ("anio_diploma", "Año de diploma", 13),
    ("es_bth", "¿Es BTH?", 10),
    ("apoderado_nombre", "Apoderado", 26),
    ("apoderado_relacion", "Relación del apoderado", 20),
    ("apoderado_ci", "CI del apoderado", 17),
    ("apoderado_telefono", "Teléfono del apoderado", 19),
    ("apoderado_direccion", "Dirección del apoderado", 30),
    ("referencia_nombre_completo", "Referencia personal", 26),
    ("referencia_parentesco", "Parentesco de referencia", 21),
    ("referencia_telefono", "Teléfono de referencia", 19),
    ("observacion", "Observación", 32),
    ("registrado_por", "Registrado por (Marketing)", 25),
    ("activo", "Activo", 10),
]

_NARANJA = "DC661F"
_FILL_HEADER = PatternFill("solid", fgColor=_NARANJA)
_FONT_HEADER = Font(bold=True, color="FFFFFF", size=10)
_FONT_BODY = Font(size=10)
_BORDER = Border(
    left=Side(style="thin", color="E2E8F0"),
    right=Side(style="thin", color="E2E8F0"),
    top=Side(style="thin", color="E2E8F0"),
    bottom=Side(style="thin", color="E2E8F0"),
)

_HEADER_ALIASES = {
    "ci": "cedula_identidad",
    "cedula": "cedula_identidad",
    "documento": "cedula_identidad",
    "nombres completos": "nombres",
    "nombre": "nombres",
    "primer apellido": "apellido_paterno",
    "segundo apellido": "apellido_materno",
    "fecha nacimiento": "fecha_nacimiento",
    "fecha de nacimiento": "fecha_nacimiento",
    "celular": "telefono",
    "telefono celular": "telefono",
    "email": "correo",
    "correo": "correo",
    "correo institucional": "correo_institucional",
    "correo inst": "correo_institucional",
    "email institucional": "correo_institucional",
    "estado": "estado_estudiante",
    "carrera actual": "carrera",
    "grupo": "grupo",
    "periodo": "periodo_ingreso",
    "plan de pagos": "plan_pago",
    "trabaja actualmente": "trabaja",
    "colegio de egreso": "nombre_colegio",
    "anio de bachillerato": "anio_bachiller",
    "anio de diploma": "anio_diploma",
    "telefono apoderado": "apoderado_telefono",
    "telefono referencia": "referencia_telefono",
    "notas": "observacion",
    "registrado por": "registrado_por",
    "marketing": "registrado_por",
    "asesor": "registrado_por",
    "asesor de marketing": "registrado_por",
    "registrador": "registrado_por",
}


def _norm(value: Any) -> str:
    text_value = "" if value is None else str(value).strip()
    text_value = unicodedata.normalize("NFKD", text_value)
    text_value = "".join(ch for ch in text_value if not unicodedata.combining(ch))
    text_value = re.sub(r"[^a-z0-9]+", " ", text_value.lower())
    return re.sub(r"\s+", " ", text_value).strip()


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text_value = str(value).strip()
    return text_value or None


def _parse_date(value: Any, label: str) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)):
        try:
            converted = from_excel(value)
            return converted.date() if isinstance(converted, datetime) else converted
        except Exception:
            pass
    text_value = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text_value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"{label} inválida: '{text_value}'. Usá formato AAAA-MM-DD.")


def _parse_bool(value: Any, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    text_value = _norm(value)
    if text_value in {"si", "sí", "1", "true", "verdadero", "x"}:
        return True
    if text_value in {"no", "0", "false", "falso", ""}:
        return False
    return default


def _parse_int(value: Any, label: str) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        raise ValueError(f"{label} debe ser un número entero.")


def _load_catalogs(db: Session) -> tuple[dict[str, list[dict[str, Any]]], dict[str, dict[str, int]]]:
    generos = [
        dict(r)
        for r in db.execute(
            text("SELECT id, codigo, nombre FROM sgetecba.generos WHERE activo = TRUE ORDER BY id")
        ).mappings().all()
    ]
    estados = [
        dict(r)
        for r in db.execute(
            text("SELECT id, codigo, nombre FROM sgetecba.estados_estudiante ORDER BY id")
        ).mappings().all()
    ]
    carreras = [
        dict(r)
        for r in db.execute(
            text(
                "SELECT id, codigo, nombre FROM sgetecba.carreras "
                "WHERE eliminado_en IS NULL ORDER BY nombre"
            )
        ).mappings().all()
    ]
    turnos = [
        dict(r)
        for r in db.execute(
            text("SELECT id, codigo, nombre FROM sgetecba.turnos WHERE activo = TRUE ORDER BY id")
        ).mappings().all()
    ]
    periodos = [
        dict(r)
        for r in db.execute(
            text(
                "SELECT id, codigo, nombre FROM sgetecba.periodos_academicos "
                "WHERE eliminado_en IS NULL ORDER BY nombre"
            )
        ).mappings().all()
    ]
    planes = [
        dict(r)
        for r in db.execute(
            text("SELECT id, codigo, nombre FROM sgetecba.planes_pago WHERE activo = TRUE ORDER BY id")
        ).mappings().all()
    ]
    usuarios = [
        dict(r)
        for r in db.execute(
            text("SELECT id, nombre_completo FROM sgetecba.usuarios WHERE activo = TRUE AND eliminado_en IS NULL ORDER BY nombre_completo")
        ).mappings().all()
    ]

    def mapa(filas: list[dict[str, Any]], *keys: str) -> dict[str, int]:
        result: dict[str, int] = {}
        for fila in filas:
            for key in keys:
                normalized = _norm(fila.get(key))
                if normalized and normalized not in result:
                    result[normalized] = int(fila["id"])
        return result

    mapas = {
        "genero": mapa(generos, "codigo", "nombre"),
        "estado": mapa(estados, "codigo", "nombre"),
        "carrera": mapa(carreras, "codigo", "nombre"),
        "turno": mapa(turnos, "codigo", "nombre"),
        "periodo": mapa(periodos, "codigo", "nombre"),
        "plan": mapa(planes, "codigo", "nombre"),
        "usuario": mapa(usuarios, "nombre_completo"),
    }
    # Soporte para ambas variantes lingüísticas
    for base, alt in [("inscrito", "inscripto"), ("preinscrito", "preinscripto")]:
        if base in mapas["estado"] and alt not in mapas["estado"]:
            mapas["estado"][alt] = mapas["estado"][base]
        elif alt in mapas["estado"] and base not in mapas["estado"]:
            mapas["estado"][base] = mapas["estado"][alt]

    # Aliases de carreras para importaciones
    carrera_aliases = {
        _norm("COMERCIO INTERNACIONAL"): mapas["carrera"].get(_norm("COMERCIO INTERNACIONAL Y ADMINISTRACION ADUANERA")),
        _norm("RAYOS X"): mapas["carrera"].get(_norm("RAYOS X (RADIOLOGIA)")),
        _norm("INGLES"): mapas["carrera"].get(_norm("IDIOMA INGLÉS")),
        _norm("IDIOMA INGLES"): mapas["carrera"].get(_norm("IDIOMA INGLÉS")),
    }
    for alias_k, cid in carrera_aliases.items():
        if cid and alias_k not in mapas["carrera"]:
            mapas["carrera"][alias_k] = cid

    # Aliases de períodos académicos (año simple o código flexible)
    for code, pid in list(mapas["periodo"].items()):
        if "2026" in code:
            if "anual" in code:
                mapas["periodo"]["anual 2026"] = pid
                mapas["periodo"]["anual"] = pid
            else:
                mapas["periodo"]["2026"] = pid
                mapas["periodo"]["ii 2026"] = pid
                mapas["periodo"]["2026 ii"] = pid
                mapas["periodo"]["ii"] = pid

    # Mapa de carrera -> plan mensual
    mapa_carrera_plan: dict[int, int] = {}
    for c in carreras:
        cid = int(c["id"])
        c_norm = _norm(c["nombre"])
        if "ingles" in c_norm:
            c_target = "ingles"
        elif "aduanera" in c_norm:
            c_target = "comercio internacional"
        elif "radiologia" in c_norm or "rayos x" in c_norm:
            c_target = "rayos x"
        else:
            c_target = c_norm
        for p in planes:
            p_norm = _norm(p["nombre"])
            if ("mensual" in p_norm or "modulo" in p_norm) and c_target in p_norm:
                mapa_carrera_plan[cid] = int(p["id"])
                break
    mapas["carrera_plan_mensual"] = mapa_carrera_plan

    catalogos = {
        "generos": generos,
        "estados": estados,
        "carreras": carreras,
        "turnos": turnos,
        "periodos": periodos,
        "planes": planes,
        "usuarios": usuarios,
    }
    return catalogos, mapas


def _header_values() -> list[str]:
    return [header for _, header, _ in COLUMNAS]


def _style_sheet(ws, headers: list[str], widths: list[int]) -> None:
    for index, (header, width) in enumerate(zip(headers, widths), start=1):
        cell = ws.cell(row=1, column=index, value=header)
        cell.fill = _FILL_HEADER
        cell.font = _FONT_HEADER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _BORDER
        ws.column_dimensions[get_column_letter(index)].width = width
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"


def _save_workbook(wb: Workbook) -> bytes:
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def generar_plantilla_estudiantes(db: Session) -> bytes:
    catalogos, _ = _load_catalogs(db)
    wb = Workbook()
    ws = wb.active
    ws.title = "Estudiantes"
    _style_sheet(ws, _header_values(), [width for _, _, width in COLUMNAS])

    ws_cat = wb.create_sheet("Catálogos")
    catalog_headers = [
        "Géneros",
        "Estados",
        "Carreras",
        "Turnos",
        "Períodos",
        "Planes de pago",
        "Tipos de inscripción",
        "Sí / No",
    ]
    catalog_widths = [18, 20, 42, 16, 28, 28, 20, 10]
    _style_sheet(ws_cat, catalog_headers, catalog_widths)

    columnas = [
        [g["nombre"] for g in catalogos["generos"]],
        [e["nombre"] for e in catalogos["estados"]],
        [c["nombre"] for c in catalogos["carreras"]],
        [t["nombre"] for t in catalogos["turnos"]],
        [p["nombre"] for p in catalogos["periodos"]],
        [p["nombre"] for p in catalogos["planes"]],
        ["NUEVO", "REGULAR", "REINGRESO"],
        ["SI", "NO"],
    ]
    for col_index, values in enumerate(columnas, start=1):
        for row_index, value in enumerate(values, start=2):
            cell = ws_cat.cell(row=row_index, column=col_index, value=value)
            cell.font = _FONT_BODY
            cell.border = _BORDER
            cell.alignment = Alignment(vertical="center", wrap_text=True)

    ws_inst = wb.create_sheet("Instrucciones")
    ws_inst.column_dimensions["A"].width = 110
    instrucciones = [
        "INSTRUCCIONES PARA COMPLETAR EL FORMATO DE ESTUDIANTES",
        "",
        "1. Complete una fila por estudiante en la hoja 'Estudiantes'.",
        "2. No modifique ni elimine los encabezados de la primera fila.",
        "3. Son obligatorios: Cédula de identidad, Nombres y Apellido paterno.",
        "4. Las fechas deben escribirse como AAAA-MM-DD (ejemplo: 2004-08-23).",
        "5. Los campos ¿Trabaja?, ¿Es BTH? y Activo aceptan SI o NO.",
        "6. Género, Estado del estudiante, Carrera, Turno, Período de ingreso y Plan de pago",
        "   deben coincidir con los valores de la hoja 'Catálogos'.",
        "7. El Código de estudiante es opcional; si se deja vacío, el administrador puede asignarlo después.",
        "8. Las cédulas duplicadas serán rechazadas y se informarán al finalizar la importación.",
        "9. Guarde el archivo en formato .xlsx antes de importarlo.",
    ]
    for row_index, texto in enumerate(instrucciones, start=1):
        cell = ws_inst.cell(row=row_index, column=1, value=texto)
        cell.font = Font(bold=row_index == 1, size=11 if row_index == 1 else 10, color="0F172A")
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    return _save_workbook(wb)


def exportar_estudiantes_excel(
    db: Session,
    search: str | None = None,
    estado_estudiante_id: int | None = None,
    genero_id: int | None = None,
    activo: bool | None = None,
    registrado_por_id: int | None = None,
    ci_duplicado: bool | None = None,
) -> bytes:
    filters = ["e.eliminado_en IS NULL"]
    params: dict[str, Any] = {}

    search_value = search.strip() if search else ""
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

    rows = db.execute(
        text(f"""
            SELECT
                e.codigo_estudiante,
                e.cedula_identidad,
                e.emision_ci,
                e.extension_ci,
                e.nombres,
                e.apellido_paterno,
                e.apellido_materno,
                g.nombre AS genero_nombre,
                e.fecha_nacimiento,
                e.phone AS telefono,
                e.correo::text AS correo,
                e.correo_institucional,
                e.direccion,
                ee.nombre AS estado_nombre,
                c.nombre AS carrera_nombre,
                t.nombre AS turno_nombre,
                pa.nombre AS periodo_nombre,
                e.tipo_inscripcion,
                pp.nombre AS plan_pago_nombre,
                e.fecha_inscripcion,
                e.gestion_ingreso,
                e.trabaja,
                e.lugar_trabajo,
                e.horario_trabajo,
                e.nombre_colegio,
                e.tipo_colegio,
                e.ciudad_colegio,
                e.anio_bachiller,
                e.anio_diploma,
                e.es_bth,
                e.apoderado_nombre,
                e.apoderado_relacion,
                e.apoderado_ci,
                e.apoderado_telefono,
                e.apoderado_direccion,
                e.referencia_nombre_completo,
                e.referencia_parentesco,
                e.referencia_telefono,
                e.observacion,
                e.activo,
                u.nombre_completo AS registrado_por_nombre
            FROM sgetecba.estudiantes e
            LEFT JOIN sgetecba.generos g ON g.id = e.genero_id
            LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
            LEFT JOIN sgetecba.carreras c ON c.id = e.carrera_id
            LEFT JOIN sgetecba.turnos t ON t.id = e.turno_id
            LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = e.periodo_ingreso_id
            LEFT JOIN sgetecba.planes_pago pp ON pp.id = e.plan_pago_id
            LEFT JOIN sgetecba.usuarios u ON u.id = e.registrado_por_id
            WHERE {where_sql}
            ORDER BY e.nombre_completo, e.id
        """),
        params,
    ).mappings().all()

    wb = Workbook()
    ws = wb.active
    ws.title = "Estudiantes"
    _style_sheet(ws, _header_values(), [width for _, _, width in COLUMNAS])

    for row_index, row in enumerate(rows, start=2):
        values = [
            row.get("codigo_estudiante"),
            row.get("cedula_identidad"),
            row.get("emision_ci"),
            row.get("extension_ci"),
            row.get("nombres"),
            row.get("apellido_paterno"),
            row.get("apellido_materno"),
            row.get("genero_nombre"),
            row.get("fecha_nacimiento"),
            row.get("telefono"),
            row.get("correo"),
            row.get("correo_institucional"),
            row.get("direccion"),
            row.get("estado_nombre"),
            row.get("carrera_nombre"),
            row.get("turno_nombre"),
            row.get("periodo_nombre"),
            row.get("tipo_inscripcion"),
            row.get("plan_pago_nombre"),
            row.get("fecha_inscripcion"),
            row.get("gestion_ingreso"),
            "SI" if row.get("trabaja") else "NO",
            row.get("lugar_trabajo"),
            row.get("horario_trabajo"),
            row.get("nombre_colegio"),
            row.get("tipo_colegio"),
            row.get("ciudad_colegio"),
            row.get("anio_bachiller"),
            row.get("anio_diploma"),
            "SI" if row.get("es_bth") else "NO",
            row.get("apoderado_nombre"),
            row.get("apoderado_relacion"),
            row.get("apoderado_ci"),
            row.get("apoderado_telefono"),
            row.get("apoderado_direccion"),
            row.get("referencia_nombre_completo"),
            row.get("referencia_parentesco"),
            row.get("referencia_telefono"),
            row.get("observacion"),
            row.get("registrado_por_nombre"),
            "SI" if row.get("activo") else "NO",
        ]
        for col_index, value in enumerate(values, start=1):
            cell = ws.cell(row=row_index, column=col_index, value=value)
            cell.font = _FONT_BODY
            cell.border = _BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if isinstance(value, (date, datetime)):
                cell.number_format = "DD/MM/YYYY"

    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNAS))}{ws.max_row}"
    return _save_workbook(wb)


def _header_lookup() -> dict[str, str]:
    lookup = {_norm(header): key for key, header, _ in COLUMNAS}
    lookup.update({_norm(alias): key for alias, key in _HEADER_ALIASES.items()})
    return lookup


def importar_estudiantes_excel_stream(
    db: Session, file_bytes: bytes, registrado_por_id: int | None
) -> Generator[str, None, None]:
    try:
        wb = load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
    except Exception as exc:
        raise ValueError("No se pudo leer el archivo. Asegurate de que sea un Excel .xlsx válido.") from exc

    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    header_row = next(rows_iter, None)
    if not header_row:
        raise ValueError("El archivo está vacío o no tiene encabezados.")

    lookup = _header_lookup()
    column_map: dict[str, int] = {}
    for index, header in enumerate(header_row):
        key = lookup.get(_norm(header))
        if key and key not in column_map:
            column_map[key] = index

    obligatorias = ["cedula_identidad", "nombres", "apellido_paterno"]
    faltantes = [key for key in obligatorias if key not in column_map]
    if faltantes:
        etiquetas = {key: header for key, header, _ in COLUMNAS}
        raise ValueError(
            "Faltan columnas obligatorias: "
            + ", ".join(etiquetas.get(key, key) for key in faltantes)
        )

    catalogos, mapas = _load_catalogs(db)
    estado_default = mapas["estado"].get("preinscrito")
    if estado_default is None:
        estado_default = mapas["estado"].get("interesado")
    if estado_default is None:
        estado_default = mapas["estado"].get("activo")

    def valor(row: tuple[Any, ...], key: str) -> Any:
        index = column_map.get(key)
        if index is None or index >= len(row):
            return None
        return row[index]

    def resolver(
        row: tuple[Any, ...],
        col_key: str,
        cat_key: str,
        label: str,
        default: int | None = None,
        obligatorio: bool = False,
    ) -> int | None:
        raw = valor(row, col_key)
        if raw is None or _text(raw) is None:
            if obligatorio and default is None:
                raise ValueError(f"El campo '{label}' es obligatorio.")
            return default
        normalized = _norm(raw)
        resolved = mapas.get(cat_key, {}).get(normalized)
        if resolved is None:
            if obligatorio:
                raise ValueError(f"{label} '{_text(raw)}' no existe en el catálogo.")
            return default
        return resolved

    # Filtramos filas con datos reales para calcular el total exacto de antemano
    filas_con_indice = [
        (idx, r) for idx, r in enumerate(rows_iter, start=2)
        if r and any(cell not in (None, "") for cell in r)
    ]
    total = len(filas_con_indice)
    yield json.dumps({"tipo": "inicio", "total": total}, ensure_ascii=False) + "\n"

    creados = 0
    errores: list[str] = []

    for progreso_idx, (row_index, row) in enumerate(filas_con_indice, start=1):
        cedula = _text(valor(row, "cedula_identidad")) or ""
        nombres = _text(valor(row, "nombres")) or ""
        apellido_paterno = _text(valor(row, "apellido_paterno")) or ""
        nombre_completo = f"{nombres} {apellido_paterno}".strip() or "Estudiante sin nombre"

        try:
            if not cedula:
                raise ValueError("La cédula de identidad es obligatoria.")
            if not nombres:
                raise ValueError("Los nombres son obligatorios.")
            if not apellido_paterno:
                raise ValueError("El apellido paterno es obligatorio.")

            carrera_id = resolver(row, "carrera", "carrera", "Carrera", obligatorio=True)
            turno_id = resolver(row, "turno", "turno", "Turno", default=None, obligatorio=False)
            estado_id = resolver(
                row, "estado_estudiante", "estado", "Estado del estudiante", default=estado_default, obligatorio=False
            )
            genero_id = resolver(row, "genero", "genero", "Género", default=None, obligatorio=False)

            raw_periodo = _text(valor(row, "periodo_ingreso"))
            periodo_id = resolver(
                row, "periodo_ingreso", "periodo", "Período de ingreso", default=None, obligatorio=False
            )

            raw_plan = _text(valor(row, "plan_pago"))
            plan_id = None
            if raw_plan:
                norm_p = _norm(raw_plan)
                plan_id = mapas.get("plan", {}).get(norm_p)
                if not plan_id and ("mensu" in norm_p or "mesu" in norm_p or "seme" in norm_p):
                    carrera_planes = mapas.get("carrera_plan_mensual", {})
                    plan_id = carrera_planes.get(carrera_id) or mapas.get("plan", {}).get("mensual")

            obs_base = _text(valor(row, "observacion")) or ""
            notas = []
            if raw_periodo and not periodo_id:
                notas.append(f"Período ingreso: {raw_periodo}")
            if raw_plan and not plan_id:
                notas.append(f"Plan de pago: {raw_plan}")
            if notas:
                tag = "[" + "; ".join(notas) + "]"
                observacion_final = f"{obs_base} {tag}".strip() if obs_base else tag
            else:
                observacion_final = obs_base or None

            tipo_inscripcion = _text(valor(row, "tipo_inscripcion"))
            data = EstudianteCreate(
                codigo_estudiante=_text(valor(row, "codigo_estudiante")),
                cedula_identidad=cedula,
                emision_ci=_text(valor(row, "emision_ci")),
                extension_ci=_text(valor(row, "extension_ci")),
                nombres=nombres,
                apellido_paterno=apellido_paterno,
                apellido_materno=_text(valor(row, "apellido_materno")),
                genero_id=genero_id,
                fecha_nacimiento=_parse_date(valor(row, "fecha_nacimiento"), "Fecha de nacimiento"),
                telefono=_text(valor(row, "telefono")),
                correo=_text(valor(row, "correo")),
                correo_institucional=_text(valor(row, "correo_institucional")),
                direccion=_text(valor(row, "direccion")),
                estado_estudiante_id=estado_id,
                carrera_id=carrera_id,
                turno_id=turno_id,
                periodo_ingreso_id=periodo_id,
                plan_pago_id=plan_id,
                tipo_inscripcion=tipo_inscripcion.upper() if tipo_inscripcion else "NUEVO",
                fecha_inscripcion=_parse_date(valor(row, "fecha_inscripcion"), "Fecha de inscripción"),
                gestion_ingreso=_parse_date(valor(row, "gestion_ingreso"), "Gestión de ingreso"),
                trabaja=_parse_bool(valor(row, "trabaja"), False),
                lugar_trabajo=_text(valor(row, "lugar_trabajo")),
                horario_trabajo=_text(valor(row, "horario_trabajo")),
                nombre_colegio=_text(valor(row, "nombre_colegio")),
                tipo_colegio=_text(valor(row, "tipo_colegio")),
                ciudad_colegio=_text(valor(row, "ciudad_colegio")),
                anio_bachiller=_parse_int(valor(row, "anio_bachiller"), "Año bachiller"),
                anio_diploma=_parse_int(valor(row, "anio_diploma"), "Año de diploma"),
                es_bth=_parse_bool(valor(row, "es_bth"), False),
                apoderado_nombre=_text(valor(row, "apoderado_nombre")),
                apoderado_relacion=_text(valor(row, "apoderado_relacion")),
                apoderado_ci=_text(valor(row, "apoderado_ci")),
                apoderado_telefono=_text(valor(row, "apoderado_telefono")),
                apoderado_direccion=_text(valor(row, "apoderado_direccion")),
                referencia_nombre_completo=_text(valor(row, "referencia_nombre_completo")),
                referencia_parentesco=_text(valor(row, "referencia_parentesco")),
                referencia_telefono=_text(valor(row, "referencia_telefono")),
                observacion=observacion_final,
                activo=_parse_bool(valor(row, "activo"), True),
            )
            registrador_fila = resolver(
                row, "registrado_por", "usuario", "Registrador", default=registrado_por_id, obligatorio=False
            )
            create_estudiante(db, data, registrador_fila or registrado_por_id)
            creados += 1

            yield json.dumps({
                "tipo": "progreso",
                "actual": progreso_idx,
                "total": total,
                "estudiante": nombre_completo,
                "ci": cedula,
                "exito": True,
                "creados": creados,
                "omitidos": len(errores),
            }, ensure_ascii=False) + "\n"

        except ValueError as exc:
            db.rollback()
            msg = f"Fila {row_index}: {exc}"
            errores.append(msg)
            yield json.dumps({
                "tipo": "progreso",
                "actual": progreso_idx,
                "total": total,
                "estudiante": nombre_completo,
                "ci": cedula,
                "exito": False,
                "error": msg,
                "creados": creados,
                "omitidos": len(errores),
            }, ensure_ascii=False) + "\n"

        except ValidationError as exc:
            db.rollback()
            primer_error = exc.errors()[0] if exc.errors() else {}
            msg = f"Fila {row_index}: dato inválido ({primer_error.get('msg', 'revisá el formato')})."
            errores.append(msg)
            yield json.dumps({
                "tipo": "progreso",
                "actual": progreso_idx,
                "total": total,
                "estudiante": nombre_completo,
                "ci": cedula,
                "exito": False,
                "error": msg,
                "creados": creados,
                "omitidos": len(errores),
            }, ensure_ascii=False) + "\n"

        except IntegrityError:
            db.rollback()
            msg = f"Fila {row_index}: cédula o código de estudiante duplicado en la base de datos."
            errores.append(msg)
            yield json.dumps({
                "tipo": "progreso",
                "actual": progreso_idx,
                "total": total,
                "estudiante": nombre_completo,
                "ci": cedula,
                "exito": False,
                "error": msg,
                "creados": creados,
                "omitidos": len(errores),
            }, ensure_ascii=False) + "\n"

        except Exception as exc:
            db.rollback()
            msg = f"Fila {row_index}: no se pudo guardar ({exc})."
            errores.append(msg)
            yield json.dumps({
                "tipo": "progreso",
                "actual": progreso_idx,
                "total": total,
                "estudiante": nombre_completo,
                "ci": cedula,
                "exito": False,
                "error": msg,
                "creados": creados,
                "omitidos": len(errores),
            }, ensure_ascii=False) + "\n"

    resultado_final = {
        "ok": len(errores) == 0,
        "total": total,
        "creados": creados,
        "omitidos": total - creados,
        "errores": errores[:100],
    }
    yield json.dumps({"tipo": "fin", "resultado": resultado_final}, ensure_ascii=False) + "\n"


def importar_estudiantes_excel(
    db: Session, file_bytes: bytes, registrado_por_id: int | None
) -> dict[str, Any]:
    ultimo_resultado = None
    for linea in importar_estudiantes_excel_stream(db, file_bytes, registrado_por_id):
        try:
            dato = json.loads(linea)
            if dato.get("tipo") == "fin":
                ultimo_resultado = dato.get("resultado")
        except Exception:
            pass

    return ultimo_resultado or {
        "ok": False,
        "total": 0,
        "creados": 0,
        "omitidos": 0,
        "errores": ["No se pudo completar el procesamiento del archivo."],
    }
