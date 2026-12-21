from datetime import date, datetime
from html import escape
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A3, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.asistencias_filtros import build_asistencia_filtros
from app.services.pdf_utils import NARANJA, encabezado_institucional, caja_resumen

_PAGE_WIDTH = landscape(A3)[0]
_PAGE_HEIGHT = landscape(A3)[1]
_MARGIN = 1.2 * cm
_PRINT_WIDTH = _PAGE_WIDTH - 2 * _MARGIN
_STYLES = getSampleStyleSheet()
_CELL = ParagraphStyle("AsistenciaCelda", parent=_STYLES["Normal"], fontName="Helvetica", fontSize=6.5, leading=8, splitLongWords=True)
_CELL_CENTER = ParagraphStyle("AsistenciaCeldaCentro", parent=_CELL, alignment=1)
_HEADER = ParagraphStyle("AsistenciaCabecera", parent=_CELL_CENTER, fontName="Helvetica-Bold", fontSize=7, leading=8, textColor=colors.HexColor("#334155"))
_MONTHS = ("ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE")
_STATUS_COLORS = {
    "P": colors.HexColor("#22a06b"),
    "A": colors.HexColor("#d9534f"),
    "T": colors.HexColor("#e6ad25"),
    "J": colors.HexColor("#718096"),
}
_STATUS_TEXT_STYLES = {
    status: ParagraphStyle(f"AsistenciaEstado{status}", parent=_CELL_CENTER, fontName="Helvetica-Bold", textColor=colors.white)
    for status in _STATUS_COLORS
}


def _paragraph(value: str | None, style: ParagraphStyle = _CELL) -> Paragraph:
    return Paragraph(escape(str(value or "—")).replace("\n", "<br/>"), style)


def _status_code(codigo: str | None, nombre: str | None) -> str:
    text_value = f"{codigo or ''} {nombre or ''}".upper()
    if "PRESENT" in text_value:
        return "P"
    if "AUSENT" in text_value or "FALTA" in text_value:
        return "A"
    if "TARD" in text_value or "RETRAS" in text_value:
        return "T"
    if "JUSTIF" in text_value or "LICEN" in text_value:
        return "J"
    return "—"


def _fecha_corta(value: date | datetime | str | None) -> str:
    if isinstance(value, (date, datetime)):
        return value.strftime("%d/%m")
    return str(value or "")[:5]


def _filtros_sesiones(
    fecha_desde: date | None,
    fecha_hasta: date | None,
    oferta_asignatura_id: int | None,
    periodo_ids: list[int] | None,
    carrera_ids: list[int] | None,
    asignatura_nombres: list[str] | None,
) -> tuple[str, dict]:
    conditions = [
        "sa.eliminado_en IS NULL",
        "sa.estado_sesion != 'CANCELADA'",
        "oa.eliminado_en IS NULL",
    ]
    params: dict = {}
    for column, value, key in (
        ("sa.fecha_clase >= :fecha_desde", fecha_desde, "fecha_desde"),
        ("sa.fecha_clase <= :fecha_hasta", fecha_hasta, "fecha_hasta"),
        ("sa.oferta_asignatura_id = :oferta_asignatura_id", oferta_asignatura_id, "oferta_asignatura_id"),
    ):
        if value is not None:
            conditions.append(column)
            params[key] = value
    if periodo_ids:
        conditions.append("oa.periodo_academico_id = ANY(:periodo_ids)")
        params["periodo_ids"] = periodo_ids
    if carrera_ids:
        conditions.append("oa.carrera_id = ANY(:carrera_ids)")
        params["carrera_ids"] = carrera_ids
    if asignatura_nombres:
        conditions.append("UPPER(TRIM(asig.nombre)) = ANY(:asignatura_nombres)")
        params["asignatura_nombres"] = [name.strip().upper() for name in asignatura_nombres]
    return " AND ".join(conditions), params


def generar_pdf_asistencias(
    db: Session,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    estudiante_id: int | None = None,
    oferta_asignatura_id: int | None = None,
    estudiante_q: str | None = None,
    periodo_ids: list[int] | None = None,
    carrera_ids: list[int] | None = None,
    asignatura_nombres: list[str] | None = None,
    estados: list[str] | None = None,
) -> bytes:
    where, params = build_asistencia_filtros(
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        estudiante_id=estudiante_id,
        oferta_asignatura_id=oferta_asignatura_id,
        estudiante_q=estudiante_q,
        periodo_ids=periodo_ids,
        carrera_ids=carrera_ids,
        asignatura_nombres=asignatura_nombres,
        estados=estados,
    )
    registros_filtrados = db.execute(text(f"""
        SELECT da.estudiante_id, e.nombre_completo, e.cedula_identidad,
               COALESCE(i.codigo_estudiante_origen, e.codigo_estudiante, '') AS codigo
        FROM sgetecba.detalle_asistencia da
        JOIN sgetecba.sesiones_asistencia sa ON sa.id = da.sesion_asistencia_id
        JOIN sgetecba.estudiantes e ON e.id = da.estudiante_id
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
        JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
        LEFT JOIN sgetecba.inscripciones i ON i.estudiante_id = e.id
            AND i.oferta_asignatura_id = oa.id AND i.eliminado_en IS NULL AND i.activo IS TRUE
        LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
        LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        WHERE {where}
        ORDER BY e.nombre_completo
    """), params).mappings().all()

    estudiantes: dict[int, dict] = {}
    for row in registros_filtrados:
        estudiantes[int(row["estudiante_id"])] = {
            "nombre": row["nombre_completo"] or "",
            "ci": row["cedula_identidad"] or "",
            "codigo": row["codigo"] or "",
        }

    sesiones = []
    detalles = []
    if estudiantes:
        where_sesiones, params_sesiones = _filtros_sesiones(
            fecha_desde, fecha_hasta, oferta_asignatura_id,
            periodo_ids, carrera_ids, asignatura_nombres,
        )
        sesiones = db.execute(text(f"""
            SELECT sa.id, sa.fecha_clase, sa.hora_inicio,
                   oa.id AS oferta_id,
                   asig.nombre AS asignatura, asig.codigo AS codigo,
                   c.nombre AS carrera, pa.nombre AS periodo,
                   t.nombre AS turno, na.nombre AS nivel,
                   (SELECT CONCAT_WS(' ', d.nombres, d.apellidos)
                    FROM sgetecba.asignaciones_docente ad
                    JOIN sgetecba.docentes d ON d.id = ad.docente_id
                    WHERE ad.oferta_asignatura_id = oa.id
                      AND ad.activo IS TRUE AND ad.eliminado_en IS NULL
                    ORDER BY ad.id DESC LIMIT 1) AS docente,
                   (SELECT COUNT(*)
                    FROM sgetecba.inscripciones i
                    WHERE i.oferta_asignatura_id = oa.id
                      AND i.activo IS TRUE AND i.eliminado_en IS NULL) AS total_inscritos
            FROM sgetecba.sesiones_asistencia sa
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
            JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
            LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
            LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
            LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
            LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
            WHERE {where_sesiones}
            ORDER BY sa.fecha_clase ASC, sa.hora_inicio ASC, asig.nombre ASC
        """), params_sesiones).mappings().all()
        sesiones = [dict(row) for row in sesiones]
        session_ids = [int(row["id"]) for row in sesiones]
        if session_ids:
            detalles = db.execute(text("""
                SELECT da.estudiante_id, da.sesion_asistencia_id,
                       da.observacion, ea.codigo, ea.nombre AS estado, ea.cuenta_como_falta
                FROM sgetecba.detalle_asistencia da
                LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
                WHERE da.eliminado_en IS NULL
                  AND da.estudiante_id = ANY(:estudiante_ids)
                  AND da.sesion_asistencia_id = ANY(:session_ids)
            """), {"estudiante_ids": list(estudiantes), "session_ids": session_ids}).mappings().all()

    estado_por_celda: dict[tuple[int, int], str] = {}
    observacion_por_celda: dict[tuple[int, int], str] = {}
    cuenta_por_estudiante: dict[int, int] = {student_id: 0 for student_id in estudiantes}
    for detalle in detalles:
        student_id = int(detalle["estudiante_id"])
        session_id = int(detalle["sesion_asistencia_id"])
        code = _status_code(detalle["codigo"], detalle["estado"])
        estado_por_celda[(student_id, session_id)] = code
        if detalle["observacion"]:
            observacion_por_celda[(student_id, session_id)] = str(detalle["observacion"])
        if detalle["cuenta_como_falta"] is False:
            cuenta_por_estudiante[student_id] = cuenta_por_estudiante.get(student_id, 0) + 1

    # A3 apaisado presenta hasta 24 fechas por bloque; las fechas restantes
    # continúan en páginas posteriores con las columnas de estudiantes repetidas.
    sesiones_por_bloque = 22
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A3),
        leftMargin=_MARGIN,
        rightMargin=_MARGIN,
        topMargin=1.6 * cm,
        bottomMargin=1.3 * cm,
    )
    elementos = []
    total_sesiones = len(sesiones)
    datos_ofertas = {
        int(session["oferta_id"]): session
        for session in sesiones
    }
    bloques = [sesiones[i:i + sesiones_por_bloque] for i in range(0, total_sesiones, sesiones_por_bloque)]
    if not bloques:
        bloques = [[]]

    for indice_bloque, bloque in enumerate(bloques):
        if indice_bloque:
            elementos.append(PageBreak())
        elementos += encabezado_institucional(_PRINT_WIDTH, "Historial de Asistencia")
        ofertas_bloque = dict.fromkeys(int(session["oferta_id"]) for session in bloque)
        for oferta_id in ofertas_bloque:
            oferta = datos_ofertas[oferta_id]
            elementos += caja_resumen([
                ("Asignatura", oferta["asignatura"] or "—"),
                ("Código", oferta["codigo"] or "—"),
                ("Carrera", oferta["carrera"] or "—"),
                ("Período", oferta["periodo"] or "—"),
                ("Docente", oferta["docente"] or "—"),
                ("Turno", oferta["turno"] or "—"),
                ("Año / Nivel", oferta["nivel"] or "—"),
                ("Total inscritos", str(oferta["total_inscritos"] or 0)),
            ], _PRINT_WIDTH)

        if not estudiantes or not bloque:
            elementos += [Spacer(1, 0.6 * cm), Paragraph("No se encontraron registros para los filtros aplicados.", _STYLES["Normal"])]
            continue

        first_row: list = [
            _paragraph("#", _HEADER),
            _paragraph("Código", _HEADER),
            _paragraph("Estudiante", _HEADER),
            _paragraph("C.I.", _HEADER),
        ]
        second_row: list = ["", "", "", ""]
        month_spans: list[tuple[int, int, int]] = []
        column = 4
        session_date_counts: dict[str, int] = {}
        for session in sesiones:
            key = str(session["fecha_clase"])
            session_date_counts[key] = session_date_counts.get(key, 0) + 1
        for session_index, session in enumerate(bloque):
            session_date = session["fecha_clase"]
            month_key = (session_date.year, session_date.month) if isinstance(session_date, (date, datetime)) else (0, 0)
            label = f"{_MONTHS[month_key[1] - 1]} {month_key[0]}" if month_key[1] else "FECHA"
            if not month_spans or month_spans[-1][2] != hash(month_key):
                month_spans.append((column, column, hash(month_key)))
                first_row.append(_paragraph(label, _HEADER))
            else:
                start_col, _, month_hash = month_spans[-1]
                month_spans[-1] = (start_col, column, month_hash)
                first_row.append("")
            etiqueta_fecha = _fecha_corta(session_date)
            if session_date_counts.get(str(session_date), 0) > 1:
                etiqueta_fecha += f"\n{str(session['asignatura'] or '')[:7]}"
            second_row.append(_paragraph(etiqueta_fecha, _HEADER))
            column += 1

        stats_headers = ["P\n(Pres.)", "A\n(Aus.)", "T\n(Tard.)", "J\n(Just.)", "Total\nClases", "%\nAsistencia"]
        for title in stats_headers:
            first_row.append(_paragraph(title, _HEADER))
            second_row.append("")
        first_row.append(_paragraph("Observaciones", _HEADER))
        second_row.append("")
        table_data = [first_row, second_row]
        student_ids = sorted(estudiantes, key=lambda key: estudiantes[key]["nombre"].casefold())
        for row_number, student_id in enumerate(student_ids, start=1):
            student = estudiantes[student_id]
            marks = [estado_por_celda.get((student_id, int(session["id"])), "—") for session in bloque]
            all_marks = [estado_por_celda.get((student_id, int(session["id"])), "—") for session in sesiones]
            counts = {status: all_marks.count(status) for status in ("P", "A", "T", "J")}
            percent = (cuenta_por_estudiante.get(student_id, 0) * 100 / total_sesiones) if total_sesiones else 0
            observation_lines = []
            for session in sesiones:
                observation = observacion_por_celda.get((student_id, int(session["id"])))
                if observation:
                    observation_lines.append(
                        f"{_fecha_corta(session['fecha_clase'])}/{session['fecha_clase'].year if isinstance(session['fecha_clase'], (date, datetime)) else ''}: {observation}"
                    )
            table_data.append([
                _paragraph(str(row_number), _CELL_CENTER),
                _paragraph(student["codigo"], _CELL_CENTER),
                Paragraph(f"<b>{escape(student['nombre'])}</b>", _CELL),
                _paragraph(student["ci"], _CELL_CENTER),
                *[_paragraph(mark, _STATUS_TEXT_STYLES.get(mark, _CELL_CENTER)) for mark in marks],
                *[_paragraph(str(counts[status]), _CELL_CENTER) for status in ("P", "A", "T", "J")],
                _paragraph(str(total_sesiones), _CELL_CENTER),
                _paragraph(f"{percent:.0f}%", _CELL_CENTER),
                _paragraph("\n".join(observation_lines), _CELL),
            ])

        fixed_widths = [0.65 * cm, 1.8 * cm, 5.1 * cm, 2.2 * cm]
        stat_widths = [0.8 * cm, 0.8 * cm, 0.8 * cm, 0.8 * cm, 1.6 * cm, 2.0 * cm]
        observation_width = 4.5 * cm
        available_for_dates = _PRINT_WIDTH - sum(fixed_widths) - sum(stat_widths) - observation_width
        date_width = min(1.05 * cm, available_for_dates / max(len(bloque), 1))
        column_widths = fixed_widths + [date_width] * len(bloque) + stat_widths + [observation_width]
        table = Table(table_data, colWidths=column_widths, repeatRows=2, splitByRow=1, splitInRow=1, hAlign="LEFT")
        styles = [
            ("BACKGROUND", (0, 0), (-1, 1), colors.HexColor("#eff4f8")),
            ("TEXTCOLOR", (0, 0), (-1, 1), colors.HexColor("#334155")),
            ("FONTNAME", (0, 0), (-1, 1), "Helvetica-Bold"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("ALIGN", (2, 2), (2, -1), "LEFT"),
            ("ROWBACKGROUNDS", (0, 2), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
            ("SPAN", (0, 0), (0, 1)),
            ("SPAN", (1, 0), (1, 1)),
            ("SPAN", (2, 0), (2, 1)),
            ("SPAN", (3, 0), (3, 1)),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("MINROWHEIGHT", (0, 2), (-1, -1), 0.75 * cm),
        ]
        for start_col, end_col, _ in month_spans:
            styles.append(("SPAN", (start_col, 0), (end_col, 0)))
        stats_start = 4 + len(bloque)
        for offset in range(6):
            styles.append(("SPAN", (stats_start + offset, 0), (stats_start + offset, 1)))
        styles.append(("SPAN", (stats_start + 6, 0), (stats_start + 6, 1)))
        for student_row, student_id in enumerate(student_ids, start=2):
            for date_index, session in enumerate(bloque):
                mark = estado_por_celda.get((student_id, int(session["id"])), "—")
                if mark in _STATUS_COLORS:
                    col = 4 + date_index
                    styles.extend([
                        ("BACKGROUND", (col, student_row), (col, student_row), _STATUS_COLORS[mark]),
                        ("TEXTCOLOR", (col, student_row), (col, student_row), colors.white),
                        ("FONTNAME", (col, student_row), (col, student_row), "Helvetica-Bold"),
                    ])
        table.setStyle(TableStyle(styles))
        elementos.append(table)

    elementos.append(Spacer(1, 0.8 * cm))
    firmas = Table(
        [["________________________________________", "________________________________________"],
         ["Asistente Académico", "Sello / V°B° Dirección Académica"]],
        colWidths=[_PRINT_WIDTH / 2, _PRINT_WIDTH / 2],
    )
    firmas.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#334155")),
        ("TOPPADDING", (0, 1), (-1, 1), 3),
    ]))
    elementos.append(firmas)

    doc.build(elementos)
    buffer.seek(0)
    return buffer.read()
