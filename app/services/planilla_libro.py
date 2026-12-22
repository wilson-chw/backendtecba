import io
from copy import copy
from datetime import date
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.views import Selection
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, PageBreak
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.pdf_utils import (
    NARANJA, NARANJA_OSCURO, encabezado_institucional, caja_resumen,
)

NEGRO = colors.HexColor("#111827")
NEGRO_SUAVE = colors.HexColor("#1E293B")

GRIS_FILA  = colors.HexColor("#f8fafc")
GRIS_BORDE = colors.HexColor("#cbd5e0")
BLANCO     = colors.white

DIAS_ES = {0: "L", 1: "M", 2: "Mi", 3: "J", 4: "V", 5: "S", 6: "D"}
SESIONES_POR_PAGINA = 16


def _fmt_fecha(d) -> str:
    if not d:
        return ""
    if isinstance(d, date):
        return f"{d.day:02d}/{d.month:02d}"
    return str(d)[:5]


def _dia_inicial(d) -> str:
    if not d:
        return ""
    if isinstance(d, date):
        return DIAS_ES[d.weekday()]
    return ""


def _encabezado(info: dict) -> list:
    pw = landscape(A4)[0] - 3 * cm
    campos = [
        ("Asignatura",      info.get("asignatura", "")),
        ("Código",          info.get("codigo", "")),
        ("Carrera",         info.get("carrera", "")),
        ("Período",         info.get("periodo", "")),
        ("Docente",         info.get("docente", "—")),
        ("Turno",           info.get("turno", "—")),
        ("Año / Nivel",     info.get("nivel", "—")),
        ("Total inscritos", str(info.get("total_alumnos", 0))),
    ]
    logo_path = Path(__file__).resolve().parents[3] / "fronttecba" / "src" / "img" / "LogoTecbaPdf.png"
    logo_flowable: object = ""
    if logo_path.exists():
        logo_flowable = Image(str(logo_path), width=3.2 * cm, height=1.1 * cm, kind="proportional")

    cab_inst = Table(
        [
            [
                logo_flowable,
                Paragraph(
                    "<b>SGETECBA</b><br/><font size=8 color='#475569'>Sistema de Gestión Estudiantil TECBA</font>",
                    ParagraphStyle("cab_titulo_l", fontName="Helvetica-Bold", fontSize=12, textColor=NEGRO, leading=14),
                ),
                Paragraph(
                    f"<font size=8 color='#475569'>Generado:<br/>{date.today().strftime('%d/%m/%Y')}</font>",
                    ParagraphStyle("cab_fecha_l", fontName="Helvetica", fontSize=8, alignment=2, textColor=colors.HexColor("#475569")),
                ),
            ],
            [
                Paragraph(
                    "LISTA DE ASISTENCIA",
                    ParagraphStyle("cab_banda_l", fontName="Helvetica-Bold", fontSize=10, alignment=1, textColor=colors.white),
                ),
                "",
                "",
            ],
        ],
        colWidths=[3.6 * cm, pw - 6.6 * cm, 3.0 * cm],
    )
    cab_inst.setStyle(TableStyle([
        ("SPAN", (0, 1), (-1, 1)),
        ("BOX", (0, 0), (-1, 0), 1.0, NEGRO),
        ("BACKGROUND", (0, 1), (-1, 1), NEGRO),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, 0), 6),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
        ("TOPPADDING", (0, 1), (-1, 1), 5),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    return [cab_inst, Spacer(1, 0.25 * cm)] + caja_resumen(campos, pw)


def _tabla_asistencia(alumnos, sesiones, desde, hasta, con_datos,
                      asist_map, estados_map):
    bloque = sesiones[desde:hasta]
    n_fechas = len(bloque)
    pw = landscape(A4)[0] - 3 * cm

    w_num  = 0.6 * cm
    w_cod  = 2.0 * cm
    w_nom  = 5.2 * cm
    w_ci   = 2.0 * cm
    w_obs  = 1.4 * cm
    w_disp = pw - w_num - w_cod - w_nom - w_ci - w_obs
    w_col  = max(0.72 * cm, w_disp / max(n_fechas, 1))

    col_widths = [w_num, w_cod, w_nom, w_ci] + [w_col]*n_fechas + [w_obs]

    h1 = ["#", "Código", "Apellidos y Nombres", "C.I."]
    h1 += [_fmt_fecha(s["fecha_clase"]) for s in bloque]
    h1 += ["OBS"]

    h2 = ["", "", "", ""]
    h2 += [_dia_inicial(s["fecha_clase"]) for s in bloque]
    h2 += [""]

    filas = [h1, h2]
    for idx, a in enumerate(alumnos):
        fila = [str(idx+1), a.get("codigo",""), a.get("nombre_completo",""), a.get("cedula_identidad","") or ""]
        for s in bloque:
            if con_datos:
                key = (a["estudiante_id"], s["id"])
                eid = asist_map.get(key)
                if eid is None:
                    celda = "—"
                else:
                    nom = estados_map.get(eid, "").lower()
                    if "present" in nom:                      celda = "A"
                    elif "ausent" in nom or "falta" in nom:  celda = "F"
                    elif "licen" in nom or "justif" in nom:  celda = "L"
                    elif "tard"  in nom:                     celda = "T"
                    else:                                     celda = estados_map.get(eid,"")[:1].upper()
            else:
                celda = ""
            fila.append(celda)
        fila.append("")
        filas.append(fila)

    t = Table(filas, colWidths=col_widths, repeatRows=2)
    COL_F = 4

    estilos = [
        # encabezado fila 1 (fechas)
        ("BACKGROUND",    (0,0), (-1,0),  NEGRO),
        ("TEXTCOLOR",     (0,0), (-1,0),  BLANCO),
        ("FONTNAME",      (0,0), (-1,0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0,0), (-1,0),  7),
        ("ALIGN",         (0,0), (-1,0),  "CENTER"),
        ("VALIGN",        (0,0), (-1,0),  "MIDDLE"),
        # encabezado fila 2 (inicial día)
        ("BACKGROUND",    (0,1), (-1,1),  NEGRO_SUAVE),
        ("TEXTCOLOR",     (0,1), (-1,1),  BLANCO),
        ("FONTNAME",      (0,1), (-1,1),  "Helvetica"),
        ("FONTSIZE",      (0,1), (-1,1),  6),
        ("ALIGN",         (0,1), (-1,1),  "CENTER"),
        ("VALIGN",        (0,1), (-1,1),  "MIDDLE"),
        # datos
        ("FONTSIZE",      (0,2), (-1,-1), 7),
        ("VALIGN",        (0,2), (-1,-1), "MIDDLE"),
        # alineación columnas fijas
        ("ALIGN",         (0,2), (0,-1),  "CENTER"),
        ("ALIGN",         (1,2), (1,-1),  "CENTER"),
        ("ALIGN",         (3,2), (3,-1),  "CENTER"),
        # columnas de fechas
        ("ALIGN",         (COL_F,2), (-2,-1), "CENTER"),
        ("FONTNAME",      (COL_F,2), (-2,-1), "Helvetica-Bold"),
        # grid
        ("GRID",          (0,0), (-1,-1), 0.3, GRIS_BORDE),
        ("LINEBELOW",     (0,1), (-1,1),  1.0, NEGRO),
        # padding
        ("TOPPADDING",    (0,0), (-1,-1), 3),
        ("BOTTOMPADDING", (0,0), (-1,-1), 3),
        ("LEFTPADDING",   (0,0), (-1,-1), 3),
        ("RIGHTPADDING",  (0,0), (-1,-1), 3),
        ("MINROWHEIGHT",  (0,2), (-1,-1), 0.65*cm),
    ]

    # Fondos alternados fila a fila — deben ir ANTES de los colores de asistencia
    # para que los BACKGROUND individuales de asistencia los pisen correctamente.
    for ri in range(len(alumnos)):
        bg = BLANCO if ri % 2 == 0 else GRIS_FILA
        estilos.append(("BACKGROUND", (0, ri + 2), (-1, ri + 2), bg))

    if con_datos:
        for ri, a in enumerate(alumnos):
            rn = ri + 2
            for ci, s in enumerate(bloque):
                key = (a["estudiante_id"], s["id"])
                eid = asist_map.get(key)
                if eid is not None:
                    nom = estados_map.get(eid, "").lower()
                    cn = COL_F + ci
                    if "present" in nom:
                        estilos += [("BACKGROUND",(cn,rn),(cn,rn), colors.HexColor("#86efac")),
                                    ("TEXTCOLOR", (cn,rn),(cn,rn), colors.HexColor("#14532d"))]
                    elif "ausent" in nom or "falta" in nom:
                        estilos += [("BACKGROUND",(cn,rn),(cn,rn), colors.HexColor("#fca5a5")),
                                    ("TEXTCOLOR", (cn,rn),(cn,rn), colors.HexColor("#7f1d1d"))]
                    elif "licen" in nom or "justif" in nom:
                        estilos += [("BACKGROUND",(cn,rn),(cn,rn), colors.HexColor("#7dd3fc")),
                                    ("TEXTCOLOR", (cn,rn),(cn,rn), colors.HexColor("#0c4a6e"))]
                    elif "tard" in nom:
                        estilos += [("BACKGROUND",(cn,rn),(cn,rn), colors.HexColor("#fde047")),
                                    ("TEXTCOLOR", (cn,rn),(cn,rn), colors.HexColor("#713f12"))]

    t.setStyle(TableStyle(estilos))
    return t


def _pie(n_alumnos, styles):
    pie = ParagraphStyle("p", parent=styles["Normal"], fontSize=7,
                         textColor=colors.HexColor("#718096"))
    firmas = Table(
        [["_______________________________","_______________________________","_______________________________"],
         ["Docente Titular","Sello / V°B° Dirección","Asistente Académico"]],
        colWidths=[8*cm, 8*cm, 8*cm])
    firmas.setStyle(TableStyle([
        ("ALIGN",      (0,0),(-1,-1),"CENTER"),
        ("FONTSIZE",   (0,0),(-1,-1), 7),
        ("FONTNAME",   (0,1),(-1,1), "Helvetica-Bold"),
        ("TEXTCOLOR",  (0,0),(-1,-1), colors.HexColor("#4a5568")),
        ("TOPPADDING", (0,1),(-1,1), 3),
    ]))
    leyenda = Paragraph(
        f"Total inscritos: {n_alumnos}   ·   A = Asistió   ·   F = Falta   ·   L = Licencia/Justificado   ·   T = Tardanza",
        pie)
    return [Spacer(1,0.6*cm), firmas, Spacer(1,0.3*cm), leyenda]


def _generar(db: Session, oferta_asignatura_id: int, con_datos: bool) -> bytes:
    info_row = db.execute(text("""
        SELECT asig.nombre AS asignatura, asig.codigo AS codigo,
               c.nombre AS carrera, pa.nombre AS periodo,
               t.nombre AS turno, na.nombre AS nivel,
               CONCAT(d.nombres, ' ', d.apellidos) AS docente
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
        JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
        LEFT JOIN sgetecba.asignaciones_docente ad ON ad.oferta_asignatura_id = oa.id
            AND ad.activo = true AND ad.eliminado_en IS NULL
        LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
        WHERE oa.id = :oid AND oa.eliminado_en IS NULL LIMIT 1
    """), {"oid": oferta_asignatura_id}).mappings().first()

    if not info_row:
        return b""

    filtro_estado = "AND sa.estado_sesion != 'CANCELADA'" if con_datos else ""
    sesiones = db.execute(text(f"""
        SELECT sa.id, sa.fecha_clase
        FROM sgetecba.sesiones_asistencia sa
        WHERE sa.oferta_asignatura_id = :oid
          AND sa.eliminado_en IS NULL
          AND sa.estado_sesion != 'CANCELADA'
          {filtro_estado}
        ORDER BY sa.fecha_clase ASC
    """), {"oid": oferta_asignatura_id}).mappings().all()
    sesiones = [dict(s) for s in sesiones]

    alumnos = db.execute(text("""
        SELECT e.id AS estudiante_id,
               COALESCE(i.codigo_estudiante_origen, e.codigo_estudiante, '') AS codigo,
               e.nombre_completo, e.cedula_identidad
        FROM sgetecba.inscripciones i
        JOIN sgetecba.estudiantes e ON e.id = i.estudiante_id AND e.eliminado_en IS NULL
        WHERE i.oferta_asignatura_id = :oid AND i.eliminado_en IS NULL AND i.activo = true
        ORDER BY e.nombre_completo
    """), {"oid": oferta_asignatura_id}).mappings().all()
    alumnos = [dict(a) for a in alumnos]

    asist_map: dict = {}
    estados_map: dict = {}
    if con_datos and sesiones:
        ids = [s["id"] for s in sesiones]
        rows = db.execute(text("""
            SELECT da.estudiante_id, da.sesion_asistencia_id, da.estado_asistencia_id
            FROM sgetecba.detalle_asistencia da
            WHERE da.sesion_asistencia_id = ANY(:ids) AND da.eliminado_en IS NULL
        """), {"ids": ids}).mappings().all()
        for r in rows:
            asist_map[(r["estudiante_id"], r["sesion_asistencia_id"])] = r["estado_asistencia_id"]
        for r in db.execute(text("SELECT id, nombre FROM sgetecba.estados_asistencia")).mappings().all():
            estados_map[r["id"]] = r["nombre"]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            leftMargin=1.5*cm, rightMargin=1.5*cm,
                            topMargin=1.5*cm, bottomMargin=1.5*cm)
    styles = getSampleStyleSheet()
    info = {
        "asignatura":    info_row["asignatura"] or "",
        "codigo":        info_row["codigo"] or "",
        "carrera":       info_row["carrera"] or "",
        "periodo":       info_row["periodo"] or "",
        "turno":         info_row["turno"] or "—",
        "nivel":         info_row["nivel"] or "—",
        "docente":       info_row["docente"] or "—",
        "total_alumnos": len(alumnos),
    }

    elementos = _encabezado(info)

    if not sesiones:
        nd = ParagraphStyle("nd", parent=styles["Normal"], fontSize=10,
                            textColor=colors.HexColor("#718096"), alignment=1)
        elementos += [Spacer(1,1*cm),
                      Paragraph("No hay sesiones registradas para esta oferta.", nd)]
    else:
        total = len(sesiones)
        inicio = 0
        primera = True
        while inicio < total:
            fin = min(inicio + SESIONES_POR_PAGINA, total)
            if not primera:
                elementos.append(PageBreak())
                elementos += _encabezado(info)
            elementos.append(_tabla_asistencia(
                alumnos, sesiones, inicio, fin,
                con_datos, asist_map, estados_map))
            inicio = fin
            primera = False

    elementos += _pie(len(alumnos), styles)
    doc.build(elementos)
    buf.seek(0)
    return buf.read()


def generar_planilla_libro(db: Session, oferta_asignatura_id: int) -> bytes:
    return _generar(db, oferta_asignatura_id, con_datos=False)


def generar_historial_libro(db: Session, oferta_asignatura_id: int) -> bytes:
    return _generar(db, oferta_asignatura_id, con_datos=True)


def generar_historial_libro_excel(db: Session, oferta_asignatura_id: int) -> bytes:
    """Exporta el historial detallado con las mismas fechas y marcas del libro PDF."""
    info_row = db.execute(text("""
        SELECT asig.nombre AS asignatura, asig.codigo AS codigo,
               c.nombre AS carrera, pa.nombre AS periodo,
               t.nombre AS turno, na.nombre AS nivel,
               CONCAT(d.nombres, ' ', d.apellidos) AS docente
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
        JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
        LEFT JOIN sgetecba.asignaciones_docente ad ON ad.oferta_asignatura_id = oa.id
            AND ad.activo = true AND ad.eliminado_en IS NULL
        LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
        WHERE oa.id = :oid AND oa.eliminado_en IS NULL LIMIT 1
    """), {"oid": oferta_asignatura_id}).mappings().first()
    if not info_row:
        return b""

    sesiones = db.execute(text("""
        SELECT sa.id, sa.fecha_clase
        FROM sgetecba.sesiones_asistencia sa
        WHERE sa.oferta_asignatura_id = :oid
          AND sa.eliminado_en IS NULL AND sa.estado_sesion != 'CANCELADA'
        ORDER BY sa.fecha_clase ASC
    """), {"oid": oferta_asignatura_id}).mappings().all()
    alumnos = db.execute(text("""
        SELECT e.id AS estudiante_id,
               COALESCE(i.codigo_estudiante_origen, e.codigo_estudiante, '') AS codigo,
               e.nombre_completo, e.cedula_identidad
        FROM sgetecba.inscripciones i
        JOIN sgetecba.estudiantes e ON e.id = i.estudiante_id AND e.eliminado_en IS NULL
        WHERE i.oferta_asignatura_id = :oid AND i.eliminado_en IS NULL AND i.activo = true
        ORDER BY e.nombre_completo
    """), {"oid": oferta_asignatura_id}).mappings().all()

    asistencia = {}
    estados = {}
    if sesiones:
        registros = db.execute(text("""
            SELECT da.estudiante_id, da.sesion_asistencia_id,
                   da.estado_asistencia_id, da.observacion, ea.nombre AS estado
            FROM sgetecba.detalle_asistencia da
            LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
            WHERE da.sesion_asistencia_id = ANY(:ids) AND da.eliminado_en IS NULL
        """), {"ids": [s["id"] for s in sesiones]}).mappings().all()
        for registro in registros:
            asistencia[(registro["estudiante_id"], registro["sesion_asistencia_id"])] = registro
        estados = {r["id"]: (r["nombre"] or "") for r in db.execute(
            text("SELECT id, nombre FROM sgetecba.estados_asistencia")
        ).mappings().all()}

    naranja = "FFF4511E"
    azul = "FF111827"
    azul_claro = "FFEFF4F8"
    borde = "FFCBD5E1"
    wb = Workbook()
    ws = wb.active
    ws.title = "Historial de asistencia"
    ws.sheet_view.showGridLines = False
    # No congelar columnas en una planilla dinámica: Excel puede duplicar el
    # bloque fijo al combinar varias hojas y abrir el libro con vista partida.
    ws.freeze_panes = None
    ws.sheet_view.pane = None
    ws.sheet_view.topLeftCell = "A1"
    ws.sheet_view.selection = [Selection(activeCell="A1", sqref="A1")]
    n_sesiones = len(sesiones)
    col_p = 5 + n_sesiones
    col_obs = col_p + 5
    ultima = col_obs + 1
    ultima_letra = get_column_letter(ultima)
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins.left = ws.page_margins.right = 0.25
    ws.page_margins.top = ws.page_margins.bottom = 0.45
    ws.print_area = f"A1:{ultima_letra}{max(14 + len(alumnos), 17)}"

    # Cabecera institucional y título.
    ws.merge_cells("A1:B3")
    logo_path = Path(__file__).resolve().parents[3] / "fronttecba" / "src" / "img" / "LogoTecbaPdf.png"
    if logo_path.exists():
        try:
            logo = ExcelImage(str(logo_path))
            logo.width, logo.height = 135, 45
            ws.add_image(logo, "A1")
        except Exception:
            ws["A1"] = "TECBA"
            ws["A1"].font = Font(name="Arial", size=20, bold=True, italic=True)
    else:
        ws["A1"] = "TECBA"
        ws["A1"].font = Font(name="Arial", size=20, bold=True, italic=True)
    ws.merge_cells(f"C1:{get_column_letter(ultima - 2)}1")
    ws["C1"] = "SGETECBA"
    ws["C1"].font = Font(name="Arial", size=16, bold=True, color="FFF4511E")
    ws.merge_cells(f"C2:{get_column_letter(ultima - 2)}2")
    ws["C2"] = "Sistema de Gestión Estudiantil TECBA"
    ws["C2"].font = Font(name="Arial", size=10, color="FF475569")
    ws.merge_cells(f"{get_column_letter(ultima - 1)}1:{ultima_letra}2")
    ws.cell(1, ultima - 1, f"Generado:\n{date.today().strftime('%d/%m/%Y')}")
    ws.cell(1, ultima - 1).alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
    ws.cell(1, ultima - 1).font = Font(name="Arial", size=9, color="FF475569")
    for row in ws.iter_rows(min_row=1, max_row=3, min_col=1, max_col=ultima):
        for cell in row:
            cell.fill = PatternFill("solid", fgColor="FFFFF7F2")
    ws.merge_cells(f"A4:{ultima_letra}4")
    ws["A4"] = "HISTORIAL DE ASISTENCIA"
    ws["A4"].fill = PatternFill("solid", fgColor=naranja)
    ws["A4"].font = Font(name="Arial", size=13, bold=True, color="FFFFFFFF")
    ws["A4"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[4].height = 26

    datos_meta = [
        ("Asignatura", info_row["asignatura"] or "—"),
        ("Código", info_row["codigo"] or "—"),
        ("Carrera", info_row["carrera"] or "—"),
        ("Período", info_row["periodo"] or "—"),
        ("Docente", info_row["docente"] or "—"),
        ("Turno", info_row["turno"] or "—"),
        ("Año / Nivel", info_row["nivel"] or "—"),
        ("Total inscritos", str(len(alumnos))),
    ]
    grupos = [
        (1, max(1, ultima // 4)),
        (max(1, ultima // 4) + 1, max(2, ultima // 2)),
        (max(2, ultima // 2) + 1, max(3, (ultima * 3) // 4)),
        (max(3, (ultima * 3) // 4) + 1, ultima),
    ]
    for idx, (label, value) in enumerate(datos_meta):
        start, end = grupos[idx % 4]
        row = 5 if idx < 4 else 7
        ws.merge_cells(start_row=row, start_column=start, end_row=row, end_column=end)
        ws.merge_cells(start_row=row + 1, start_column=start, end_row=row + 1, end_column=end)
        cell_label = ws.cell(row, start, label)
        cell_value = ws.cell(row + 1, start, value)
        for cell in (cell_label, cell_value):
            cell.fill = PatternFill("solid", fgColor="FFFFE9E0")
            cell.border = Border(left=Side(style="thin", color=naranja), right=Side(style="thin", color=naranja), top=Side(style="thin", color=naranja), bottom=Side(style="thin", color=naranja))
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        cell_label.font = Font(name="Arial", size=8, color="FF475569")
        cell_value.font = Font(name="Arial", size=10, bold=True, color=azul)
    ws.row_dimensions[5].height = 20
    ws.row_dimensions[6].height = 24
    ws.row_dimensions[7].height = 20
    ws.row_dimensions[8].height = 24
    ws.row_dimensions[9].height = 6

    # Encabezados con meses agrupados, fechas por clase y resumen por estudiante.
    for col, titulo in [(1, "#"), (2, "Código"), (3, "Estudiante"), (4, "C.I.")]:
        ws.merge_cells(start_row=10, start_column=col, end_row=11, end_column=col)
        cell = ws.cell(10, col, titulo)
        cell.fill = PatternFill("solid", fgColor=azul)
        cell.font = Font(name="Arial", size=9, bold=True, color="FFFFFFFF")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for idx, sesion in enumerate(sesiones, start=5):
        fecha = sesion["fecha_clase"]
        meses_es = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]
        mes = f"{meses_es[fecha.month - 1]} {fecha.year}" if fecha else ""
        cell = ws.cell(10, idx, mes)
        cell.fill = PatternFill("solid", fgColor=azul)
        cell.font = Font(name="Arial", size=8, bold=True, color="FFFFFFFF")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.cell(11, idx, fecha.strftime("%d/%m") if fecha else "")
        ws.cell(11, idx).fill = PatternFill("solid", fgColor=azul_claro)
        ws.cell(11, idx).font = Font(name="Arial", size=8, bold=True, color=azul)
        ws.cell(11, idx).alignment = Alignment(horizontal="center", vertical="center")
    if sesiones:
        inicio_mes = 5
        mes_actual = f"{sesiones[0]['fecha_clase'].year}-{sesiones[0]['fecha_clase'].month:02d}" if sesiones[0]["fecha_clase"] else ""
        for idx in range(6, 5 + n_sesiones + 1):
            fecha_idx = sesiones[idx - 5]["fecha_clase"] if idx < 5 + n_sesiones else None
            mes_idx = f"{fecha_idx.year}-{fecha_idx.month:02d}" if fecha_idx else ""
            if idx == 5 + n_sesiones or mes_idx != mes_actual:
                if idx - inicio_mes > 1:
                    ws.merge_cells(start_row=10, start_column=inicio_mes, end_row=10, end_column=idx - 1)
                inicio_mes = idx
                mes_actual = mes_idx
    resumen_headers = ["P (Pres.)", "A (Aus.)", "T (Tard.)", "J (Just.)", "Total clases", "% Asistencia", "Observaciones"]
    for offset, titulo in enumerate(resumen_headers):
        col = col_p + offset
        ws.merge_cells(start_row=10, start_column=col, end_row=11, end_column=col)
        cell = ws.cell(10, col, titulo)
        cell.fill = PatternFill("solid", fgColor=azul)
        cell.font = Font(name="Arial", size=8, bold=True, color="FFFFFFFF")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    def codigo_marca(nombre_estado: str) -> str:
        nombre = nombre_estado.lower()
        if "licen" in nombre or "justif" in nombre:
            return "J"
        if "present" in nombre:
            return "P"
        if "tard" in nombre or "retras" in nombre:
            return "T"
        if "ausent" in nombre or "falta" in nombre:
            return "A"
        return "—"

    colores_marca = {"P": ("FF22A879", "FFFFFFFF"), "A": ("FFE45858", "FFFFFFFF"), "T": ("FFF0B429", "FF172033"), "J": ("FF7494B8", "FFFFFFFF")}
    thin_border = Border(left=Side(style="thin", color=borde), right=Side(style="thin", color=borde), top=Side(style="thin", color=borde), bottom=Side(style="thin", color=borde))
    for numero, alumno in enumerate(alumnos, start=1):
        row = 11 + numero
        marks = []
        observaciones = []
        counts = {"P": 0, "A": 0, "T": 0, "J": 0}
        for i, sesion in enumerate(sesiones):
            item = asistencia.get((alumno["estudiante_id"], sesion["id"]))
            estado = (item["estado"] if item else "") or estados.get(item["estado_asistencia_id"], "") if item else ""
            normalizado = estado.lower()
            marca = codigo_marca(normalizado)
            marks.append(marca)
            if marca in counts:
                counts[marca] += 1
            nota = (item["observacion"] or "").strip() if item else ""
            if nota:
                fecha_txt = sesion["fecha_clase"].strftime("%d/%m/%Y") if sesion["fecha_clase"] else ""
                observaciones.append(f"{fecha_txt}: {nota}")
        porcentaje = ((counts["P"] + counts["T"] + counts["J"]) / len(sesiones)) if sesiones else 0
        values = [numero, alumno["codigo"] or "", alumno["nombre_completo"] or "", alumno["cedula_identidad"] or ""] + marks + [counts["P"], counts["A"], counts["T"], counts["J"], len(sesiones), porcentaje, "\n".join(observaciones) or "—"]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row, col, value)
            cell.border = thin_border
            cell.fill = PatternFill("solid", fgColor="FFFFFFFF" if numero % 2 else "FFF8FAFC")
            cell.font = Font(name="Arial", size=9, color=azul)
            cell.alignment = Alignment(horizontal="left" if col in (3, ultima) else "center", vertical="center", wrap_text=True)
            if 5 <= col < col_p and value in colores_marca:
                fill_color, text_color = colores_marca[value]
                cell.fill = PatternFill("solid", fgColor=fill_color)
                cell.font = Font(name="Arial", size=9, bold=True, color=text_color)
            if col == col_p + 5:
                cell.number_format = "0%"
        ws.row_dimensions[row].height = max(23, min(60, 15 * max(1, len(observaciones))))

    ws.column_dimensions["A"].width = 6
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 32
    ws.column_dimensions["D"].width = 14
    for col in range(5, col_p):
        ws.column_dimensions[get_column_letter(col)].width = 9
    for col, width in zip(range(col_p, ultima + 1), [11, 11, 11, 11, 13, 14, 42]):
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.row_dimensions[10].height = 28
    ws.row_dimensions[11].height = 24

    firmas_row = 13 + len(alumnos)
    mitad = max(1, ultima // 2)
    ws.merge_cells(start_row=firmas_row, start_column=1, end_row=firmas_row, end_column=mitad)
    ws.merge_cells(start_row=firmas_row, start_column=mitad + 1, end_row=firmas_row, end_column=ultima)
    ws.cell(firmas_row, 1, "________________________________________")
    ws.cell(firmas_row, mitad + 1, "________________________________________")
    ws.cell(firmas_row, 1).alignment = ws.cell(firmas_row, mitad + 1).alignment = Alignment(horizontal="center")
    ws.merge_cells(start_row=firmas_row + 1, start_column=1, end_row=firmas_row + 1, end_column=mitad)
    ws.merge_cells(start_row=firmas_row + 1, start_column=mitad + 1, end_row=firmas_row + 1, end_column=ultima)
    ws.cell(firmas_row + 1, 1, "Asistente Académico")
    ws.cell(firmas_row + 1, mitad + 1, "Sello / V°B° Dirección Académica")
    for col in (1, mitad + 1):
        ws.cell(firmas_row + 1, col).font = Font(name="Arial", size=9, bold=True, color=azul)
        ws.cell(firmas_row + 1, col).alignment = Alignment(horizontal="center")

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output.read()


def generar_historiales_libro_excel(db: Session, oferta_asignatura_ids: list[int]) -> bytes:
    """Combina una hoja de historial detallado por materia en un solo Excel."""
    ids = list(dict.fromkeys(oferta_asignatura_ids))
    if not ids:
        return b""
    combined = Workbook()
    combined.remove(combined.active)
    used_names: set[str] = set()

    for index, oferta_id in enumerate(ids, start=1):
        data = generar_historial_libro_excel(db, oferta_id)
        if not data:
            continue
        source_book = load_workbook(io.BytesIO(data))
        source = source_book.active
        materia = str(source["A6"].value or f"Materia {index}")
        base_name = " ".join(materia.split())[:25] or f"Materia {index}"
        sheet_name = base_name
        suffix = 2
        while sheet_name in used_names:
            sheet_name = f"{base_name[:27 - len(str(suffix))]} {suffix}"
            suffix += 1
        used_names.add(sheet_name)

        target = combined.create_sheet(sheet_name)
        for merged_range in source.merged_cells.ranges:
            target.merge_cells(str(merged_range))
        for row in source.iter_rows():
            for source_cell in row:
                target_cell = target.cell(source_cell.row, source_cell.column)
                if source_cell.has_style:
                    target_cell.font = copy(source_cell.font)
                    target_cell.fill = copy(source_cell.fill)
                    target_cell.border = copy(source_cell.border)
                    target_cell.alignment = copy(source_cell.alignment)
                    target_cell.protection = copy(source_cell.protection)
                if source_cell.value is not None:
                    target_cell.value = source_cell.value
                if source_cell.number_format:
                    target_cell.number_format = source_cell.number_format
        for key, dimension in source.column_dimensions.items():
            target.column_dimensions[key].width = dimension.width
            target.column_dimensions[key].hidden = dimension.hidden
        for key, dimension in source.row_dimensions.items():
            target.row_dimensions[key].height = dimension.height
            target.row_dimensions[key].hidden = dimension.hidden
        target.freeze_panes = None
        target.sheet_view.showGridLines = False
        target.sheet_view.pane = None
        target.sheet_view.topLeftCell = "A1"
        target.sheet_view.selection = [Selection(activeCell="A1", sqref="A1")]
        target.sheet_properties.pageSetUpPr.fitToPage = True
        target.page_setup.orientation = source.page_setup.orientation
        target.page_setup.paperSize = source.page_setup.paperSize
        target.page_setup.fitToWidth = source.page_setup.fitToWidth
        target.page_setup.fitToHeight = source.page_setup.fitToHeight
        target.page_margins.left = source.page_margins.left
        target.page_margins.right = source.page_margins.right
        target.page_margins.top = source.page_margins.top
        target.page_margins.bottom = source.page_margins.bottom
        target.print_area = source.print_area

        logo_path = Path(__file__).resolve().parents[3] / "fronttecba" / "src" / "img" / "LogoTecbaPdf.png"
        if logo_path.exists():
            try:
                logo = ExcelImage(str(logo_path))
                logo.width, logo.height = 135, 45
                target.add_image(logo, "A1")
            except Exception:
                target["A1"] = "TECBA"
                target["A1"].font = Font(name="Arial", size=20, bold=True, italic=True)

    if not combined.worksheets:
        return b""
    output = io.BytesIO()
    combined.save(output)
    output.seek(0)
    return output.read()
