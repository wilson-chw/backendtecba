import io
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# Paleta institucional TECBA
NAVY = colors.HexColor("#0b1a30")
NARANJA = colors.HexColor("#dc661f")
GRIS_TEXTO = colors.HexColor("#475569")
GRIS_BORDE = colors.HexColor("#cbd5e1")
GRIS_FILA = colors.HexColor("#f8fafc")
BLANCO = colors.white
NEGRO = colors.HexColor("#0f172a")
VERDE = colors.HexColor("#16a34a")
ROJO = colors.HexColor("#dc2626")
AMBAR = colors.HexColor("#d97706")
AZUL = colors.HexColor("#2563eb")
TEAL = colors.HexColor("#0d9488")
GRIS_NEUTRO = colors.HexColor("#64748b")

_ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
_LOGO_CANDIDATES = [
    str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaPdf.png"),
    str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaOficial.png"),
    str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoNegro.png"),
    str(_ROOT_DIR / "frontend" / "src" / "img" / "Logo.png"),
]


def _e(value: Any) -> str:
    return escape(str(value if value is not None else ""))


def _logo_flowable(height: float = 32.0, max_width: float = 120.0):
    for path in _LOGO_CANDIDATES:
        if Path(path).is_file():
            try:
                img = Image(path)
                aspect = img.imageWidth / max(float(img.imageHeight), 1.0)
                w = height * aspect
                h = height
                if w > max_width:
                    w = max_width
                    h = max_width / aspect
                img.drawHeight = h
                img.drawWidth = w
                return img
            except Exception:
                pass
    return None


class NumberedCanvas(canvas.Canvas):
    """Canvas de dos pasadas para imprimir 'Página X de Y' y pie institucional."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.setFont("Helvetica", 7.5)
            self.setFillColor(GRIS_TEXTO)
            self.drawRightString(612 - 36, 20, f"Página {self._pageNumber} de {num_pages}")
            self.drawString(
                36,
                20,
                "TECNOLÓGICO BOLIVIANO ALEMÁN · SGETECBA Informe de Rendimiento Académico",
            )
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)


def _nivel_style(nivel: str, styles) -> ParagraphStyle:
    mapping = {
        "Excelente": ParagraphStyle(
            "NvExcelente", parent=styles["Normal"], fontName="Helvetica-Bold",
            fontSize=7, leading=9, textColor=VERDE, alignment=1,
        ),
        "Bueno": ParagraphStyle(
            "NvBueno", parent=styles["Normal"], fontName="Helvetica-Bold",
            fontSize=7, leading=9, textColor=AZUL, alignment=1,
        ),
        "Regular": ParagraphStyle(
            "NvRegular", parent=styles["Normal"], fontName="Helvetica-Bold",
            fontSize=7, leading=9, textColor=AMBAR, alignment=1,
        ),
        "Critico": ParagraphStyle(
            "NvCritico", parent=styles["Normal"], fontName="Helvetica-Bold",
            fontSize=7, leading=9, textColor=ROJO, alignment=1,
        ),
        "Sin evaluar": ParagraphStyle(
            "NvSin", parent=styles["Normal"], fontName="Helvetica",
            fontSize=7, leading=9, textColor=GRIS_NEUTRO, alignment=1,
        ),
    }
    return mapping.get(nivel, mapping["Sin evaluar"])


def generar_reporte_rendimiento_academico_pdf(datos: Dict[str, Any]) -> bytes:
    """Genera el Informe de Rendimiento Académico por carrera, turno, grupo y materia."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=32,
        bottomMargin=34,
    )

    styles = getSampleStyleSheet()

    st_title = ParagraphStyle(
        "DocTitle", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=11, leading=13.5, textColor=NAVY, alignment=0,
    )
    st_subtitle = ParagraphStyle(
        "DocSub", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=8.5, leading=11, textColor=NARANJA,
    )
    st_meta = ParagraphStyle(
        "DocMeta", parent=styles["Normal"], fontName="Helvetica",
        fontSize=7.5, leading=10, textColor=GRIS_TEXTO,
    )
    st_meta_right = ParagraphStyle(
        "DocMetaR", parent=styles["Normal"], fontName="Helvetica",
        fontSize=7.5, leading=10, textColor=GRIS_TEXTO, alignment=2,
    )
    st_section = ParagraphStyle(
        "SectionH", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=9, leading=12, textColor=NAVY,
    )
    st_th = ParagraphStyle(
        "TH", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=6.2, leading=7.8, textColor=BLANCO, alignment=1,
    )
    st_th_l = ParagraphStyle(
        "THL", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=6.2, leading=7.8, textColor=BLANCO, alignment=0,
    )
    st_td = ParagraphStyle(
        "TD", parent=styles["Normal"], fontName="Helvetica",
        fontSize=7, leading=9, textColor=NEGRO,
    )
    st_td_bold = ParagraphStyle(
        "TDBold", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=7, leading=9, textColor=NEGRO,
    )
    st_td_center = ParagraphStyle(
        "TDCenter", parent=styles["Normal"], fontName="Helvetica",
        fontSize=7, leading=9, textColor=NEGRO, alignment=1,
    )
    st_td_bold_center = ParagraphStyle(
        "TDBoldCenter", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=7.2, leading=9, textColor=NEGRO, alignment=1,
    )
    st_td_bold_navy = ParagraphStyle(
        "TDBoldNavy", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=7.4, leading=9.5, textColor=NAVY,
    )
    st_small = ParagraphStyle(
        "Small", parent=styles["Normal"], fontName="Helvetica",
        fontSize=6.8, leading=8.8, textColor=GRIS_TEXTO,
    )
    st_legal = ParagraphStyle(
        "Legal", parent=styles["Normal"], fontName="Helvetica-Oblique",
        fontSize=6.8, leading=9.2, textColor=GRIS_TEXTO,
    )
    st_kpi_lbl = ParagraphStyle(
        "KpiLbl", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=6.2, leading=8, textColor=GRIS_TEXTO, alignment=1,
    )
    st_kpi_val = ParagraphStyle(
        "KpiVal", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=14, leading=16, textColor=NAVY, alignment=1,
    )
    st_kpi_sub = ParagraphStyle(
        "KpiSub", parent=styles["Normal"], fontName="Helvetica",
        fontSize=6, leading=7.5, textColor=GRIS_TEXTO, alignment=1,
    )

    story: List[Any] = []
    p_info = datos.get("periodo", {})
    resumen = datos.get("resumen", {})
    destacados = datos.get("destacados", {})
    carreras_list = datos.get("carreras", [])
    turnos_list = datos.get("turnos", [])
    grupos_list = datos.get("grupos", [])
    materias_list = datos.get("materias", [])

    t_insc = int(resumen.get("inscritos", 0) or 0)
    t_eval = int(resumen.get("evaluados", 0) or 0)
    t_apro = int(resumen.get("aprobados", 0) or 0)
    t_repro = int(resumen.get("reprobados", 0) or 0)
    t_sin = int(resumen.get("sin_nota", 0) or 0)
    tasa = float(resumen.get("tasa_aprobacion", 0) or 0)
    promedio = float(resumen.get("promedio", 0) or 0)
    cobertura = float(resumen.get("cobertura", 0) or 0)

    # ── 1. ENCABEZADO INSTITUCIONAL ───────────────────────────────────────────
    logo_flow = _logo_flowable(height=30.0, max_width=115.0)
    now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
    estado_ciclo = "Vigente / En Evaluación" if p_info.get("activo") else "Concluido / Cerrado"

    header_left = [logo_flow] if logo_flow else [Paragraph("<b>TECBA</b>", st_title)]
    header_mid = [
        Paragraph("TECNOLÓGICO BOLIVIANO ALEMÁN - TECBA", st_title),
        Paragraph("INFORME DE RENDIMIENTO ACADÉMICO", st_subtitle),
        Paragraph(
            f"<b>Período:</b> {_e(p_info.get('nombre', '—'))} ({_e(p_info.get('codigo', '—'))})",
            st_meta,
        ),
    ]
    header_right = [
        Paragraph(f"<b>Fecha emisión:</b> {now_str}", st_meta_right),
        Paragraph(f"<b>Estado ciclo:</b> {estado_ciclo}", st_meta_right),
        Paragraph("<b>Tipo:</b> Rendimiento por Carrera", st_meta_right),
    ]
    tbl_header = Table([[header_left, header_mid, header_right]], colWidths=[120, 270, 150])
    tbl_header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (0, 0), 0),
        ("RIGHTPADDING", (0, 0), (0, 0), 4),
        ("LEFTPADDING", (1, 0), (1, 0), 6),
        ("RIGHTPADDING", (1, 0), (1, 0), 4),
        ("LEFTPADDING", (2, 0), (2, 0), 4),
        ("RIGHTPADDING", (2, 0), (2, 0), 0),
        ("LINEBELOW", (0, 0), (-1, -1), 1.5, NARANJA),
    ]))
    story.append(tbl_header)
    story.append(Spacer(1, 6))

    # ── 2. RESUMEN EJECUTIVO (KPIs) ───────────────────────────────────────────
    kpis = [
        ("INSCRIPCIONES", str(t_insc), "Materia-estudiante", NAVY, "#0b1a30", colors.HexColor("#f8fafc")),
        ("EVALUADOS", str(t_eval), f"Cobertura {cobertura}%", AZUL, "#2563eb", colors.HexColor("#eff6ff")),
        ("APROBADOS", str(t_apro), f"{tasa}% de evaluados", VERDE, "#16a34a", colors.HexColor("#f0fdf4")),
        (
            "REPROBADOS", str(t_repro),
            f"{round(t_repro / t_eval * 100, 1) if t_eval > 0 else 0}% de evaluados",
            ROJO, "#dc2626", colors.HexColor("#fef2f2"),
        ),
        ("TASA APROBACIÓN", f"{tasa}%", f"{t_apro} de {t_eval} eval.", NARANJA, "#dc661f", colors.HexColor("#fff7ed")),
        ("PROMEDIO GENERAL", f"{promedio}", "Escala 0 - 100", TEAL, "#0d9488", colors.HexColor("#f0fdfa")),
    ]
    kpi_rows = [
        [Paragraph(lbl, st_kpi_lbl) for lbl, _, _, _, _, _ in kpis],
        [
            Paragraph(f"<font color='{hex_color}'>{_e(val)}</font>", st_kpi_val)
            for _, val, _, _, hex_color, _ in kpis
        ],
        [Paragraph(sub, st_kpi_sub) for _, _, sub, _, _, _ in kpis],
    ]
    tbl_kpi = Table(kpi_rows, colWidths=[90] * 6)
    kpi_style = [
        ("BOX", (0, 0), (-1, -1), 0.8, GRIS_BORDE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, 0), 5),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 1),
        ("TOPPADDING", (0, 1), (-1, 1), 0),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 0),
        ("TOPPADDING", (0, 2), (-1, 2), 0),
        ("BOTTOMPADDING", (0, 2), (-1, 2), 5),
    ]
    for i, (_, _, _, color, _, bg) in enumerate(kpis):
        kpi_style.append(("BACKGROUND", (i, 0), (i, -1), bg))
        kpi_style.append(("LINEABOVE", (i, 0), (i, 0), 2.5, color))
    tbl_kpi.setStyle(TableStyle(kpi_style))
    story.append(tbl_kpi)
    story.append(Spacer(1, 6))

    # ── 3. DESTACADOS / ALERTAS ───────────────────────────────────────────────
    if t_insc == 0:
        story.append(Table(
            [[Paragraph(
                "<b>Sin información académica:</b> este período no registra inscripciones activas ni "
                "calificaciones cargadas. El informe se genera con indicadores en cero.",
                st_td,
            )]],
            colWidths=[540],
            style=TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fff7ed")),
                ("BOX", (0, 0), (-1, -1), 0.8, NARANJA),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]),
        ))
        story.append(Spacer(1, 7))
    elif t_eval == 0:
        story.append(Table(
            [[Paragraph(
                "<b>Notas pendientes:</b> el período tiene inscripciones registradas pero aún no se han "
                "cargado calificaciones finales. Las secciones muestran la población inscrita.",
                st_td,
            )]],
            colWidths=[540],
            style=TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eff6ff")),
                ("BOX", (0, 0), (-1, -1), 0.8, AZUL),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]),
        ))
        story.append(Spacer(1, 7))
    else:
        highlight_cells = []

        mejor_c = destacados.get("mejor_carrera")
        if mejor_c:
            highlight_cells.append(Paragraph(
                "<font size=6.2 color='#166534'><b>MAYOR RENDIMIENTO POR CARRERA</b></font><br/>"
                f"<font size=8 color='#14532d'><b>{_e(mejor_c.get('carrera_nombre', '—'))}</b></font><br/>"
                f"<font size=6.8 color='#166534'>Tasa {mejor_c.get('tasa_aprobacion', 0)}% · "
                f"Prom. {mejor_c.get('promedio', 0)} · {mejor_c.get('aprobados', 0)} aprob. / "
                f"{mejor_c.get('evaluados', 0)} eval.</font>",
                st_td,
            ))
        else:
            highlight_cells.append(Paragraph("—", st_td))

        peor_c = destacados.get("carrera_mayor_reprobacion")
        if peor_c:
            highlight_cells.append(Paragraph(
                "<font size=6.2 color='#991b1b'><b>MAYOR REPROBACIÓN POR CARRERA</b></font><br/>"
                f"<font size=8 color='#7f1d1d'><b>{_e(peor_c.get('carrera_nombre', '—'))}</b></font><br/>"
                f"<font size=6.8 color='#991b1b'>{peor_c.get('reprobados', 0)} reprobados · "
                f"Tasa {peor_c.get('tasa_aprobacion', 0)}% · Prom. {peor_c.get('promedio', 0)}</font>",
                st_td,
            ))
        else:
            highlight_cells.append(Paragraph(
                "<font size=6.2 color='#166534'><b>SIN REPROBACIONES</b></font><br/>"
                "<font size=8 color='#14532d'><b>Ninguna carrera registra reprobados</b></font><br/>"
                "<font size=6.8 color='#166534'>Todas las evaluaciones fueron aprobadas.</font>",
                st_td,
            ))

        peor_m = destacados.get("materia_mayor_reprobacion")
        if peor_m:
            asignatura_txt = peor_m.get("asignatura_nombre", "—")
            if peor_m.get("asignatura_codigo"):
                asignatura_txt = f"{peor_m.get('asignatura_codigo')} - {asignatura_txt}"
            highlight_cells.append(Paragraph(
                "<font size=6.2 color='#92400e'><b>MATERIA CON MAYOR REPROBACIÓN</b></font><br/>"
                f"<font size=8 color='#78350f'><b>{_e(asignatura_txt)}</b></font><br/>"
                f"<font size=6.8 color='#92400e'>{_e(peor_m.get('carrera_nombre', '—'))} · "
                f"{peor_m.get('reprobados', 0)} reprobados · Tasa {peor_m.get('tasa_aprobacion', 0)}%</font>",
                st_td,
            ))
        else:
            mejor_m = destacados.get("mejor_materia")
            nombre = mejor_m.get("asignatura_nombre", "—") if mejor_m else "—"
            highlight_cells.append(Paragraph(
                "<font size=6.2 color='#92400e'><b>MEJOR RENDIMIENTO POR MATERIA</b></font><br/>"
                f"<font size=8 color='#78350f'><b>{_e(nombre)}</b></font><br/>"
                f"<font size=6.8 color='#92400e'>Tasa {mejor_m.get('tasa_aprobacion', 0) if mejor_m else 0}% · "
                f"Prom. {mejor_m.get('promedio', 0) if mejor_m else 0}</font>",
                st_td,
            ))

        tbl_high = Table([highlight_cells], colWidths=[180, 180, 180])
        tbl_high.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#f0fdf4")),
            ("BACKGROUND", (1, 0), (1, 0), colors.HexColor("#fef2f2")),
            ("BACKGROUND", (2, 0), (2, 0), colors.HexColor("#fff7ed")),
            ("BOX", (0, 0), (0, 0), 0.7, colors.HexColor("#86efac")),
            ("BOX", (1, 0), (1, 0), 0.7, colors.HexColor("#fca5a5")),
            ("BOX", (2, 0), (2, 0), 0.7, colors.HexColor("#fdba74")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(tbl_high)
        story.append(Spacer(1, 7))

    # ── 4. GRÁFICOS ESTADÍSTICOS ──────────────────────────────────────────────
    if t_insc > 0:
        story.append(Paragraph("<b>ANÁLISIS GRÁFICO DEL RENDIMIENTO</b>", st_section))
        story.append(Spacer(1, 2))

        d_charts = Drawing(540, 128)

        # Pastel: Aprobados / Reprobados / Sin Nota
        d_charts.add(String(10, 120, "Distribución de Inscripciones", fontName="Helvetica-Bold", fontSize=8.5, fillColor=NAVY))
        pie_data = [t_apro, t_repro, t_sin]
        if sum(pie_data) > 0:
            pc = Pie()
            pc.x = 10
            pc.y = 8
            pc.width = 80
            pc.height = 80
            pc.data = [max(v, 0.001) for v in pie_data]
            pc.labels = None
            pc.slices.strokeWidth = 0.5
            pc.slices.strokeColor = BLANCO
            pc.slices[0].fillColor = VERDE
            pc.slices[1].fillColor = ROJO
            pc.slices[2].fillColor = colors.HexColor("#94a3b8")
            d_charts.add(pc)

            legend = [
                (VERDE, f"Aprobados: {t_apro} ({round(t_apro / t_insc * 100, 1)}%)"),
                (ROJO, f"Reprobados: {t_repro} ({round(t_repro / t_insc * 100, 1)}%)"),
                (colors.HexColor("#94a3b8"), f"Sin nota: {t_sin} ({round(t_sin / t_insc * 100, 1)}%)"),
                (NARANJA, f"Evaluados: {t_eval} ({cobertura}% cobertura)"),
            ]
            for idx, (color, label) in enumerate(legend):
                y = 84 - idx * 18
                d_charts.add(Rect(110, y, 8, 8, fillColor=color, strokeColor=None))
                d_charts.add(String(123, y + 1.2, label, fontName="Helvetica-Bold", fontSize=6.8, fillColor=NAVY))

        # Barras: Tasa de aprobación por carrera (top 6 con evaluaciones)
        carreras_eval = [c for c in carreras_list if c.get("evaluados", 0) > 0][:6]
        if carreras_eval:
            titulo_barras = "Tasa de Aprobación por Carrera (%)"
            if len([c for c in carreras_list if c.get("evaluados", 0) > 0]) > 6:
                titulo_barras += " - Top 6"
            d_charts.add(String(262, 120, titulo_barras, fontName="Helvetica-Bold", fontSize=8.5, fillColor=NAVY))

            bar_vals = [float(c.get("tasa_aprobacion", 0) or 0) for c in carreras_eval]
            bar_names = []
            for c in carreras_eval:
                nom = str(c.get("carrera_nombre", ""))
                if len(nom) > 13:
                    nom = nom[:11] + ".."
                bar_names.append(nom)

            bc = VerticalBarChart()
            bc.x = 262
            bc.y = 16
            bc.height = 78
            bc.width = 268
            bc.data = [bar_vals]
            bc.categoryAxis.categoryNames = bar_names
            bc.categoryAxis.labels.fontSize = 6
            bc.categoryAxis.labels.dy = -9
            bc.bars[0].fillColor = NARANJA
            bc.valueAxis.valueMin = 0
            bc.valueAxis.valueMax = 100
            bc.valueAxis.valueStep = 20
            bc.valueAxis.labels.fontSize = 6.5
            d_charts.add(bc)
        else:
            d_charts.add(String(262, 70, "Sin calificaciones registradas para graficar.", fontName="Helvetica-Bold", fontSize=8, fillColor=GRIS_TEXTO))

        story.append(d_charts)
        story.append(Spacer(1, 7))

    # ── 5. TABLA 1: RANKING POR CARRERA ───────────────────────────────────────
    if carreras_list:
        story.append(Paragraph("<b>1. RANKING DE RENDIMIENTO POR CARRERA</b>", st_section))
        story.append(Spacer(1, 3))

        rows_c = [[
            Paragraph("<b>#</b>", st_th),
            Paragraph("<b>CARRERA PROFESIONAL</b>", st_th_l),
            Paragraph("<b>INSC.</b>", st_th),
            Paragraph("<b>EVAL.</b>", st_th),
            Paragraph("<b>APROB.</b>", st_th),
            Paragraph("<b>REPROB.</b>", st_th),
            Paragraph("<b>% APROB.</b>", st_th),
            Paragraph("<b>PROM.</b>", st_th),
            Paragraph("<b>NIVEL</b>", st_th),
        ]]
        style_c = [
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), BLANCO),
            ("BOX", (0, 0), (-1, -1), 0.8, GRIS_BORDE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 1.9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.9),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ]
        rank = 0
        for idx, c in enumerate(carreras_list, start=1):
            if c.get("evaluados", 0) > 0:
                rank += 1
                rank_txt = str(rank)
            else:
                rank_txt = "—"
            row_idx = idx
            bg = BLANCO if idx % 2 == 1 else GRIS_FILA
            if idx == 1 and c.get("evaluados", 0) > 0:
                bg = colors.HexColor("#f0fdf4")
            rows_c.append([
                Paragraph(f"<b>{rank_txt}</b>" if rank_txt != "—" else "—", st_td_center),
                Paragraph(f"<b>{_e(c.get('carrera_nombre', '—'))}</b>", st_td),
                Paragraph(str(c.get("inscritos", 0)), st_td_center),
                Paragraph(str(c.get("evaluados", 0)), st_td_center),
                Paragraph(f"<font color='#16a34a'><b>{c.get('aprobados', 0)}</b></font>", st_td_bold_center),
                Paragraph(
                    f"<font color='#dc2626'><b>{c.get('reprobados', 0)}</b></font>"
                    if c.get("reprobados", 0) > 0 else "0",
                    st_td_bold_center,
                ),
                Paragraph(f"<b>{c.get('tasa_aprobacion', 0)}%</b>", st_td_bold_center),
                Paragraph(f"{c.get('promedio', 0)}", st_td_center),
                Paragraph(_e(c.get("nivel", "Sin evaluar")), _nivel_style(c.get("nivel", "Sin evaluar"), styles)),
            ])
            style_c.append(("BACKGROUND", (0, row_idx), (-1, row_idx), bg))

        rows_c.append([
            Paragraph("", st_td_center),
            Paragraph("<b>TOTAL INSTITUCIONAL</b>", st_td_bold_navy),
            Paragraph(f"<b>{t_insc}</b>", st_td_bold_center),
            Paragraph(f"<b>{t_eval}</b>", st_td_bold_center),
            Paragraph(f"<font color='#16a34a'><b>{t_apro}</b></font>", st_td_bold_center),
            Paragraph(f"<font color='#dc2626'><b>{t_repro}</b></font>", st_td_bold_center),
            Paragraph(f"<b>{tasa}%</b>", st_td_bold_center),
            Paragraph(f"<b>{promedio}</b>", st_td_bold_center),
            Paragraph("<b>—</b>", st_td_bold_center),
        ])
        last_row = len(rows_c) - 1
        style_c += [
            ("BACKGROUND", (0, last_row), (-1, last_row), colors.HexColor("#f1f5f9")),
            ("LINEABOVE", (0, last_row), (-1, last_row), 1, NAVY),
        ]

        tbl_c = Table(rows_c, colWidths=[20, 168, 44, 44, 44, 46, 46, 46, 82], repeatRows=1)
        tbl_c.setStyle(TableStyle(style_c))
        story.append(tbl_c)
        story.append(Spacer(1, 7))

    # ── 6. TABLA 2: RENDIMIENTO POR TURNO ─────────────────────────────────────
    if turnos_list:
        story.append(Paragraph("<b>2. RENDIMIENTO POR TURNO</b>", st_section))
        story.append(Spacer(1, 3))

        rows_t = [[
            Paragraph("<b>TURNO</b>", st_th_l),
            Paragraph("<b>INSC.</b>", st_th),
            Paragraph("<b>EVAL.</b>", st_th),
            Paragraph("<b>APROB.</b>", st_th),
            Paragraph("<b>REPROB.</b>", st_th),
            Paragraph("<b>SIN NOTA</b>", st_th),
            Paragraph("<b>% APROB.</b>", st_th),
            Paragraph("<b>PROM.</b>", st_th),
        ]]
        style_t = [
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), BLANCO),
            ("BOX", (0, 0), (-1, -1), 0.8, GRIS_BORDE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 1.9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.9),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ]
        for idx, t in enumerate(turnos_list, start=1):
            rows_t.append([
                Paragraph(f"<b>{_e(t.get('turno_nombre', '—'))}</b>", st_td),
                Paragraph(str(t.get("inscritos", 0)), st_td_center),
                Paragraph(str(t.get("evaluados", 0)), st_td_center),
                Paragraph(f"<font color='#16a34a'><b>{t.get('aprobados', 0)}</b></font>", st_td_bold_center),
                Paragraph(f"<font color='#dc2626'><b>{t.get('reprobados', 0)}</b></font>", st_td_bold_center),
                Paragraph(str(t.get("sin_nota", 0)), st_td_center),
                Paragraph(f"<b>{t.get('tasa_aprobacion', 0)}%</b>", st_td_bold_center),
                Paragraph(f"{t.get('promedio', 0)}", st_td_center),
            ])
            style_t.append(("BACKGROUND", (0, idx), (-1, idx), BLANCO if idx % 2 == 1 else GRIS_FILA))

        rows_t.append([
            Paragraph("<b>TOTAL</b>", st_td_bold_navy),
            Paragraph(f"<b>{t_insc}</b>", st_td_bold_center),
            Paragraph(f"<b>{t_eval}</b>", st_td_bold_center),
            Paragraph(f"<font color='#16a34a'><b>{t_apro}</b></font>", st_td_bold_center),
            Paragraph(f"<font color='#dc2626'><b>{t_repro}</b></font>", st_td_bold_center),
            Paragraph(f"<b>{t_sin}</b>", st_td_bold_center),
            Paragraph(f"<b>{tasa}%</b>", st_td_bold_center),
            Paragraph(f"<b>{promedio}</b>", st_td_bold_center),
        ])
        last_t = len(rows_t) - 1
        style_t += [
            ("BACKGROUND", (0, last_t), (-1, last_t), colors.HexColor("#f1f5f9")),
            ("LINEABOVE", (0, last_t), (-1, last_t), 1, NAVY),
        ]
        tbl_t = Table(rows_t, colWidths=[130, 60, 62, 62, 62, 56, 60, 48], repeatRows=1)
        tbl_t.setStyle(TableStyle(style_t))
        story.append(tbl_t)
        story.append(Spacer(1, 7))

    # ── 7. TABLA 3: RENDIMIENTO POR CARRERA, TURNO Y GRUPO ────────────────────
    if grupos_list:
        story.append(Paragraph("<b>3. RENDIMIENTO POR CARRERA, TURNO Y GRUPO</b>", st_section))
        story.append(Spacer(1, 3))

        rows_g = [[
            Paragraph("<b>CARRERA</b>", st_th_l),
            Paragraph("<b>TURNO</b>", st_th),
            Paragraph("<b>GRUPO</b>", st_th),
            Paragraph("<b>INSC.</b>", st_th),
            Paragraph("<b>EVAL.</b>", st_th),
            Paragraph("<b>APROB.</b>", st_th),
            Paragraph("<b>REPROB.</b>", st_th),
            Paragraph("<b>% APROB.</b>", st_th),
            Paragraph("<b>PROM.</b>", st_th),
        ]]
        style_g = [
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), BLANCO),
            ("BOX", (0, 0), (-1, -1), 0.8, GRIS_BORDE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 1.8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ]
        for idx, g in enumerate(grupos_list, start=1):
            rows_g.append([
                Paragraph(_e(g.get("carrera_nombre", "—")), st_td),
                Paragraph(_e(g.get("turno_nombre", "—")), st_td_center),
                Paragraph(f"<b>{_e(g.get('grupo_codigo', '—'))}</b>", st_td_bold_center),
                Paragraph(str(g.get("inscritos", 0)), st_td_center),
                Paragraph(str(g.get("evaluados", 0)), st_td_center),
                Paragraph(f"<font color='#16a34a'><b>{g.get('aprobados', 0)}</b></font>", st_td_bold_center),
                Paragraph(f"<font color='#dc2626'><b>{g.get('reprobados', 0)}</b></font>", st_td_bold_center),
                Paragraph(f"<b>{g.get('tasa_aprobacion', 0)}%</b>", st_td_bold_center),
                Paragraph(f"{g.get('promedio', 0)}", st_td_center),
            ])
            style_g.append(("BACKGROUND", (0, idx), (-1, idx), BLANCO if idx % 2 == 1 else GRIS_FILA))

        rows_g.append([
            Paragraph("<b>TOTAL INSTITUCIONAL</b>", st_td_bold_navy),
            Paragraph("—", st_td_center),
            Paragraph("—", st_td_center),
            Paragraph(f"<b>{t_insc}</b>", st_td_bold_center),
            Paragraph(f"<b>{t_eval}</b>", st_td_bold_center),
            Paragraph(f"<font color='#16a34a'><b>{t_apro}</b></font>", st_td_bold_center),
            Paragraph(f"<font color='#dc2626'><b>{t_repro}</b></font>", st_td_bold_center),
            Paragraph(f"<b>{tasa}%</b>", st_td_bold_center),
            Paragraph(f"<b>{promedio}</b>", st_td_bold_center),
        ])
        last_g = len(rows_g) - 1
        style_g += [
            ("BACKGROUND", (0, last_g), (-1, last_g), colors.HexColor("#f1f5f9")),
            ("LINEABOVE", (0, last_g), (-1, last_g), 1, NAVY),
        ]
        tbl_g = Table(rows_g, colWidths=[176, 64, 46, 42, 42, 42, 44, 44, 40], repeatRows=1)
        tbl_g.setStyle(TableStyle(style_g))
        story.append(tbl_g)
        story.append(Spacer(1, 7))

    # ── 8. TABLA 4: DETALLE POR MATERIA / OFERTA ──────────────────────────────
    if materias_list:
        story.append(Paragraph("<b>4. DETALLE POR MATERIA / OFERTA ACADÉMICA</b>", st_section))
        story.append(Spacer(1, 2))
        story.append(Paragraph(
            "Ordenado priorizando las materias con mayor cantidad de reprobados.",
            st_small,
        ))
        story.append(Spacer(1, 3))

        rows_m = [[
            Paragraph("<b>CARRERA</b>", st_th_l),
            Paragraph("<b>MATERIA</b>", st_th_l),
            Paragraph("<b>TURNO</b>", st_th),
            Paragraph("<b>GRUPO</b>", st_th),
            Paragraph("<b>INSC.</b>", st_th),
            Paragraph("<b>EVAL.</b>", st_th),
            Paragraph("<b>APROB.</b>", st_th),
            Paragraph("<b>REPROB.</b>", st_th),
            Paragraph("<b>% APROB.</b>", st_th),
            Paragraph("<b>PROM.</b>", st_th),
        ]]
        style_m = [
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), BLANCO),
            ("BOX", (0, 0), (-1, -1), 0.8, GRIS_BORDE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 1.7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.7),
            ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ]
        for idx, m in enumerate(materias_list, start=1):
            materia_txt = str(m.get("asignatura_nombre") or "—")
            if m.get("asignatura_codigo"):
                materia_txt = f"{m.get('asignatura_codigo')} - {materia_txt}"
            rows_m.append([
                Paragraph(_e(m.get("carrera_nombre", "—")), st_small),
                Paragraph(_e(materia_txt), st_small),
                Paragraph(_e(m.get("turno_nombre", "—")), st_small),
                Paragraph(_e(m.get("grupo_codigo", "—")), st_small),
                Paragraph(str(m.get("inscritos", 0)), st_small),
                Paragraph(str(m.get("evaluados", 0)), st_small),
                Paragraph(f"<font color='#16a34a'><b>{m.get('aprobados', 0)}</b></font>", st_small),
                Paragraph(
                    f"<font color='#dc2626'><b>{m.get('reprobados', 0)}</b></font>"
                    if m.get("reprobados", 0) > 0 else "0",
                    st_small,
                ),
                Paragraph(f"<b>{m.get('tasa_aprobacion', 0)}%</b>", st_small),
                Paragraph(f"{m.get('promedio', 0)}", st_small),
            ])
            style_m.append(("BACKGROUND", (0, idx), (-1, idx), BLANCO if idx % 2 == 1 else GRIS_FILA))

        tbl_m = Table(
            rows_m,
            colWidths=[110, 135, 40, 34, 34, 34, 36, 38, 38, 41],
            repeatRows=1,
        )
        tbl_m.setStyle(TableStyle(style_m))
        story.append(tbl_m)
        story.append(Spacer(1, 7))

    # ── 9. METODOLOGÍA ────────────────────────────────────────────────────────
    story.append(Paragraph("<b>METODOLOGÍA Y OBSERVACIONES</b>", st_section))
    story.append(Spacer(1, 3))
    metodologia = [
        "<b>Regla de aprobación:</b> carreras modulares (Enfermería, Rayos X / Radiología) "
        "mínimo 61/100; carrera o asignatura de Idioma Inglés requiere nota mayor a 60; "
        "demás carreras mínimo 51/100.",
        "<b>Evaluados:</b> inscripciones activas con nota final registrada en el desglose de notas "
        "o en calificaciones FINAL / RECUPERATORIO / HABILITACION. <b>Sin nota:</b> inscripción "
        "activa pendiente de calificación.",
        "<b>Indicadores:</b> Tasa de aprobación = aprobados / evaluados; Promedio = media aritmética "
        "de las notas de evaluados; Cobertura = evaluados / inscritos.",
        f"<b>Fuente oficial:</b> Sistema de Gestión Estudiantil SGETECBA - período "
        f"{_e(p_info.get('nombre', '—'))} ({_e(p_info.get('codigo', '—'))}). Documento generado "
        f"automáticamente el {now_str}.",
    ]
    for item in metodologia:
        story.append(Paragraph(f"• {item}", st_small))
        story.append(Spacer(1, 2))

    story.append(Spacer(1, 8))
    bloque_firmas = [
        Paragraph(
            "<b>Certificación:</b> El presente informe refleja el rendimiento académico consolidado de las "
            "calificaciones registradas en el sistema SGETECBA para el período indicado. Los indicadores "
            "se calculan sobre las inscripciones vigentes y las notas oficialmente cargadas.",
            st_legal,
        ),
        Spacer(1, 12),
        Table(
            [[
                Paragraph(
                    "___________________________________<br/><b>DIRECCIÓN ACADÉMICA</b><br/>"
                    "Tecnológico Boliviano Alemán",
                    st_td_center,
                ),
                Paragraph(
                    "___________________________________<br/><b>COORDINACIÓN ACADÉMICA</b><br/>"
                    "Control de Estudios y Evaluación",
                    st_td_center,
                ),
            ]],
            colWidths=[270, 270],
        ),
    ]
    story.append(KeepTogether(bloque_firmas))

    doc.build(story, canvasmaker=NumberedCanvas)
    return buffer.getvalue()
