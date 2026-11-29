import io
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
    KeepTogether,
)
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.pdfgen import canvas

# Paleta oficial institucional de TECBA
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

_ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
_LOGO_OFFICIAL_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaPdf.png")
_LOGO_ALT_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaOficial.png")
_LOGO_NEGRO_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoNegro.png")
_LOGO_BASE_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "Logo.png")


def _logo_flowable(height: float = 32.0, max_width: float = 120.0):
    """Carga el logotipo institucional acotándolo tanto en alto como en ancho para evitar colisiones."""
    for path in [_LOGO_OFFICIAL_PATH, _LOGO_ALT_PATH, _LOGO_NEGRO_PATH, _LOGO_BASE_PATH]:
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
    """Canvas de dos pasadas para imprimir 'Página X de Y' y pie de página formal."""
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
            self.drawRightString(
                612 - 36,
                20,
                f"Página {self._pageNumber} de {num_pages}",
            )
            self.drawString(
                36,
                20,
                "TECNOLÓGICO BOLIVIANO ALEMÁN · SGETECBA Informe Oficial de Cierre de Ciclo",
            )
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)


def generar_reporte_cierre_gestion_pdf(datos: Dict[str, Any]) -> bytes:
    """Genera el Informe Oficial de Cierre de Gestión y Ciclo Académico en PDF con tablas y gráficos balanceados."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=32,
        bottomMargin=38,
    )

    styles = getSampleStyleSheet()

    st_title = ParagraphStyle(
        "DocTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=13.5,
        textColor=NAVY,
        alignment=0,
    )
    st_subtitle = ParagraphStyle(
        "DocSub",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=11,
        textColor=NARANJA,
    )
    st_meta = ParagraphStyle(
        "DocMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=10,
        textColor=GRIS_TEXTO,
    )
    st_meta_right = ParagraphStyle(
        "DocMetaR",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=10,
        textColor=GRIS_TEXTO,
        alignment=2,
    )
    st_section = ParagraphStyle(
        "SectionH",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=NAVY,
    )
    st_th = ParagraphStyle(
        "TH",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=9.5,
        textColor=BLANCO,
        alignment=1,
    )
    st_th_l = ParagraphStyle(
        "THL",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=9.5,
        textColor=BLANCO,
        alignment=0,
    )
    st_td = ParagraphStyle(
        "TD",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=9.5,
        textColor=NEGRO,
    )
    st_td_center = ParagraphStyle(
        "TDCenter",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=9.5,
        textColor=NEGRO,
        alignment=1,
    )
    st_td_bold_center = ParagraphStyle(
        "TDBoldCenter",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=9.5,
        textColor=NEGRO,
        alignment=1,
    )
    st_td_bold_navy = ParagraphStyle(
        "TDBoldNavy",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=10,
        textColor=NAVY,
    )
    st_td_carrera_sub = ParagraphStyle(
        "TDCarreraSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=9.5,
        textColor=NEGRO,
        leftIndent=14,
    )
    st_badge_green = ParagraphStyle(
        "BadgeG",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=9.5,
        textColor=VERDE,
        alignment=1,
    )
    st_badge_red = ParagraphStyle(
        "BadgeR",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=9.5,
        textColor=ROJO,
        alignment=1,
    )
    st_badge_amber = ParagraphStyle(
        "BadgeA",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=9.5,
        textColor=AMBAR,
        alignment=1,
    )

    story: List[Any] = []

    # 1. ENCABEZADO INSTITUCIONAL
    logo_flow = _logo_flowable(height=30.0, max_width=115.0)
    now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
    p_info = datos.get("periodo", {})

    header_cell_left = []
    if logo_flow:
        header_cell_left.append(logo_flow)
    else:
        header_cell_left.append(Paragraph("<b>TECBA</b>", st_title))

    header_cell_mid = [
        Paragraph("TECNOLÓGICO BOLIVIANO ALEMÁN - TECBA", st_title),
        Paragraph("INFORME OFICIAL DE CIERRE DE CICLO ACADÉMICO", st_subtitle),
        Paragraph(f"<b>Período:</b> {p_info.get('nombre', '—')} ({p_info.get('codigo', '—')})", st_meta),
    ]

    header_cell_right = [
        Paragraph(f"<b>Fecha emisión:</b> {now_str}", st_meta_right),
        Paragraph(f"<b>Estado ciclo:</b> {'Vigente / En Evaluación' if p_info.get('activo') else 'Concluido / Cerrado'}", st_meta_right),
        Paragraph("<b>Tipo:</b> Balance Académico", st_meta_right),
    ]

    tbl_header = Table(
        [[header_cell_left, header_cell_mid, header_cell_right]],
        colWidths=[120, 275, 145],
    )
    tbl_header.setStyle(
        TableStyle([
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
        ])
    )
    story.append(tbl_header)
    story.append(Spacer(1, 8))

    # 2. RESUMEN EJECUTIVO (KPIs)
    resumen = datos.get("resumen", {})
    t_est = resumen.get("total_estudiantes", 0)
    t_ins = resumen.get("total_inscriptos", 0)
    t_aba = resumen.get("total_abandonos", 0)
    t_con = resumen.get("total_congelados", 0)
    t_otr = resumen.get("total_otros", 0)
    retencion = round((t_ins / t_est * 100), 1) if t_est > 0 else 0.0

    kpi_data = [
        [
            Paragraph("<b>TOTAL ESTUDIANTES</b>", st_td_center),
            Paragraph("<b>INSCRITOS ACTIVOS</b>", st_td_center),
            Paragraph("<b>DESERCIÓN (ABANDONOS)</b>", st_td_center),
            Paragraph("<b>CONGELAMIENTOS</b>", st_td_center),
            Paragraph("<b>TASA RETENCIÓN</b>", st_td_center),
        ],
        [
            Paragraph(f"<font size=12><b>{t_est}</b></font>", st_td_bold_center),
            Paragraph(f"<font size=12 color='#16a34a'><b>{t_ins}</b></font>", st_badge_green),
            Paragraph(f"<font size=12 color='#dc2626'><b>{t_aba}</b></font>", st_badge_red),
            Paragraph(f"<font size=12 color='#d97706'><b>{t_con}</b></font>", st_badge_amber),
            Paragraph(f"<font size=12 color='#0b1a30'><b>{retencion}%</b></font>", st_td_bold_center),
        ],
        [
            Paragraph("Población vinculada", st_meta),
            Paragraph("Pasan a Pend. Matrícula", st_meta),
            Paragraph("Se resguardan intactos", st_meta),
            Paragraph("Licencias y reservas", st_meta),
            Paragraph("Eficacia académica", st_meta),
        ]
    ]
    tbl_kpi = Table(kpi_data, colWidths=[108, 108, 108, 108, 108])
    tbl_kpi.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), GRIS_FILA),
            ("BACKGROUND", (0, 1), (-1, 1), BLANCO),
            ("BACKGROUND", (0, 2), (-1, 2), GRIS_FILA),
            ("BOX", (0, 0), (-1, -1), 0.8, GRIS_BORDE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ])
    )
    story.append(tbl_kpi)
    story.append(Spacer(1, 10))

    # 3. GRÁFICOS ESTADÍSTICOS (REPORTLAB DRAWINGS)
    carreras_list = datos.get("carreras", [])
    story.append(Paragraph("<b>ANÁLISIS GRÁFICO INSTITUCIONAL</b>", st_section))
    story.append(Spacer(1, 3))

    d_charts = Drawing(540, 130)

    # Gráfico de Pastel (Estados) con Leyenda Limpia Lateral (sin etiquetas superpuestas)
    pie_data = [t_ins, t_aba, t_con]
    if t_otr > 0:
        pie_data.append(t_otr)

    if sum(pie_data) > 0 and t_est > 0:
        # Título pastel
        d_charts.add(String(15, 118, "Distribución de Estados", fontName="Helvetica-Bold", fontSize=8.5, fillColor=NAVY))

        pc = Pie()
        pc.x = 15
        pc.y = 8
        pc.width = 90
        pc.height = 90
        pc.data = [max(v, 0.001) for v in pie_data]
        pc.labels = None  # Desactivamos etiquetas circulares para evitar colisiones
        pc.slices.strokeWidth = 0.5
        pc.slices.strokeColor = BLANCO
        pc.slices[0].fillColor = VERDE
        pc.slices[1].fillColor = ROJO
        pc.slices[2].fillColor = AMBAR
        if t_otr > 0:
            pc.slices[3].fillColor = AZUL
        d_charts.add(pc)

        # Leyenda lateral limpia alineada a la derecha del pastel
        pct_ins = round((t_ins / t_est) * 100, 1)
        pct_aba = round((t_aba / t_est) * 100, 1)
        pct_con = round((t_con / t_est) * 100, 1)

        # Ítem 1: Inscritos
        d_charts.add(Rect(116, 75, 8.5, 8.5, fillColor=VERDE, strokeColor=None))
        d_charts.add(String(129, 76.5, f"Inscritos: {t_ins} ({pct_ins}%)", fontName="Helvetica-Bold", fontSize=7.5, fillColor=NAVY))

        # Ítem 2: Abandonos
        d_charts.add(Rect(116, 52, 8.5, 8.5, fillColor=ROJO, strokeColor=None))
        d_charts.add(String(129, 53.5, f"Abandonos: {t_aba} ({pct_aba}%)", fontName="Helvetica-Bold", fontSize=7.5, fillColor=NAVY))

        # Ítem 3: Congelados
        d_charts.add(Rect(116, 29, 8.5, 8.5, fillColor=AMBAR, strokeColor=None))
        d_charts.add(String(129, 30.5, f"Congelados: {t_con} ({pct_con}%)", fontName="Helvetica-Bold", fontSize=7.5, fillColor=NAVY))

        if t_otr > 0:
            pct_otr = round((t_otr / t_est) * 100, 1)
            d_charts.add(Rect(116, 10, 8.5, 8.5, fillColor=AZUL, strokeColor=None))
            d_charts.add(String(129, 11.5, f"Otros: {t_otr} ({pct_otr}%)", fontName="Helvetica-Bold", fontSize=7.5, fillColor=NAVY))

    # Gráfico de Barras (Inscritos por Carrera - Top 5)
    top_carreras = sorted(carreras_list, key=lambda x: x.get("inscritos", 0), reverse=True)[:5]
    if top_carreras:
        bar_vals = [c.get("inscritos", 0) for c in top_carreras]
        bar_names = []
        for c in top_carreras:
            nom = c.get("carrera_nombre", "")
            if len(nom) > 13:
                nom = nom[:11] + ".."
            bar_names.append(nom)

        d_charts.add(String(270, 118, "Inscritos Activos por Carrera (Top)", fontName="Helvetica-Bold", fontSize=8.5, fillColor=NAVY))

        bc = VerticalBarChart()
        bc.x = 270
        bc.y = 15
        bc.height = 88
        bc.width = 255
        bc.data = [bar_vals]
        bc.categoryAxis.categoryNames = bar_names
        bc.categoryAxis.labels.fontSize = 7
        bc.categoryAxis.labels.dy = -10
        bc.bars[0].fillColor = NARANJA
        bc.valueAxis.valueMin = 0
        max_v = max(bar_vals) if bar_vals else 10
        bc.valueAxis.valueMax = max(max_v + 2, 5)
        bc.valueAxis.labels.fontSize = 7
        d_charts.add(bc)

    story.append(d_charts)
    story.append(Spacer(1, 10))

    # 4. TABLA 1: DESGLOSE POR CARRERAS ACADÉMICAS
    story.append(Paragraph("<b>1. DESGLOSE Y BALANCE POR CARRERA ACADÉMICA</b>", st_section))
    story.append(Spacer(1, 3))

    rows_carreras = [
        [
            Paragraph("<b>CARRERA PROFESIONAL</b>", st_th),
            Paragraph("<b>TOTAL</b>", st_th),
            Paragraph("<b>INSCRITOS</b>", st_th),
            Paragraph("<b>ABANDONOS</b>", st_th),
            Paragraph("<b>CONGELADOS</b>", st_th),
            Paragraph("<b>% RETENCIÓN</b>", st_th),
        ]
    ]

    for c in carreras_list:
        c_tot = c.get("total", 0)
        c_ins = c.get("inscritos", 0)
        c_aba = c.get("abandonos", 0)
        c_con = c.get("congelados", 0)
        c_ret = round((c_ins / c_tot * 100), 1) if c_tot > 0 else 0.0

        rows_carreras.append([
            Paragraph(f"<b>{c.get('carrera_nombre', '—')}</b>", st_td),
            Paragraph(str(c_tot), st_td_center),
            Paragraph(f"<font color='#16a34a'><b>{c_ins}</b></font>", st_badge_green),
            Paragraph(f"<font color='#dc2626'><b>{c_aba}</b></font>", st_badge_red if c_aba > 0 else st_td_center),
            Paragraph(f"<font color='#d97706'><b>{c_con}</b></font>", st_badge_amber if c_con > 0 else st_td_center),
            Paragraph(f"<b>{c_ret}%</b>", st_td_bold_center),
        ])

    # Fila de Totales Generales
    rows_carreras.append([
        Paragraph("<b>TOTAL INSTITUCIONAL</b>", st_td_bold_navy),
        Paragraph(f"<b>{t_est}</b>", st_td_bold_center),
        Paragraph(f"<font color='#16a34a'><b>{t_ins}</b></font>", st_badge_green),
        Paragraph(f"<font color='#dc2626'><b>{t_aba}</b></font>", st_badge_red),
        Paragraph(f"<font color='#d97706'><b>{t_con}</b></font>", st_badge_amber),
        Paragraph(f"<b>{retencion}%</b>", st_td_bold_center),
    ])

    tbl_carreras = Table(rows_carreras, colWidths=[210, 66, 66, 66, 66, 66])
    tbl_carreras.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), BLANCO),
            ("BOX", (0, 0), (-1, -1), 0.8, GRIS_BORDE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ("ROWBACKGROUNDS", (0, 1), (-1, -2), [BLANCO, GRIS_FILA]),
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f1f5f9")),
            ("LINEABOVE", (0, -1), (-1, -1), 1, NAVY),
        ])
    )
    story.append(tbl_carreras)
    story.append(Spacer(1, 10))

    # 5. TABLA 2: DISTRIBUCIÓN AGRUPADA POR CARRERA, TURNO Y GRUPO
    turnos_grupos_list = datos.get("turnos_grupos", [])
    if turnos_grupos_list:
        story.append(Paragraph("<b>2. DISTRIBUCIÓN DE ALUMNOS POR CARRERA, TURNO Y GRUPO</b>", st_section))
        story.append(Spacer(1, 3))

        # Agrupación jerárquica por Carrera
        carreras_agrupadas: Dict[str, List[dict]] = {}
        for tg in turnos_grupos_list:
            carr = tg.get("carrera_nombre") or "Sin Carrera"
            carreras_agrupadas.setdefault(carr, []).append(tg)

        rows_tg = [
            [
                Paragraph("<b>CARRERA / TURNO</b>", st_th),
                Paragraph("<b>GRUPO / PARALELO</b>", st_th),
                Paragraph("<b>TOTAL ESTUDIANTES</b>", st_th),
            ]
        ]
        t_style_cmds = [
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), BLANCO),
            ("BOX", (0, 0), (-1, -1), 0.8, GRIS_BORDE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ]

        row_idx = 1
        total_general_tg = 0

        # Ordenar carreras por volumen de alumnos desc
        carreras_ordenadas = sorted(
            carreras_agrupadas.items(),
            key=lambda item: sum(x.get("total", 0) for x in item[1]),
            reverse=True,
        )

        for carr_nom, grupos in carreras_ordenadas:
            subtotal_carr = sum(g.get("total", 0) for g in grupos)
            total_general_tg += subtotal_carr
            num_asigs = len(grupos)

            # Fila de Encabezado de Carrera (Agrupación principal)
            rows_tg.append([
                Paragraph(f"<b>{carr_nom.upper()}</b>", st_td_bold_navy),
                Paragraph(f"<i>{num_asigs} paralelo{'s' if num_asigs > 1 else ''}</i>", st_meta_right),
                Paragraph(f"<b>Subtotal: {subtotal_carr} est.</b>", st_td_bold_center),
            ])
            t_style_cmds.append(("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor("#e2e8f0")))
            t_style_cmds.append(("LINEABOVE", (0, row_idx), (-1, row_idx), 0.8, NAVY))
            row_idx += 1

            # Filas de detalle (Turnos y Grupos de esta Carrera)
            # Ordenar por turno y grupo
            grupos_ordenados = sorted(grupos, key=lambda x: (x.get("turno_nombre", ""), x.get("grupo_codigo", "")))
            for g in grupos_ordenados:
                t_nom = g.get("turno_nombre") or "Por asignar"
                if t_nom == "Sin Turno":
                    t_nom = "Por asignar"

                g_cod = str(g.get("grupo_codigo") or "—").strip()
                if g_cod in ["Sin Grupo", "—", ""]:
                    g_lbl = "Por asignar"
                elif g_cod.lower().startswith("grupo"):
                    g_lbl = g_cod
                else:
                    g_lbl = f"Grupo {g_cod}"

                tot = g.get("total", 0)
                rows_tg.append([
                    Paragraph(f"• Turno {t_nom}", st_td_carrera_sub),
                    Paragraph(g_lbl, st_td_center),
                    Paragraph(str(tot), st_td_center),
                ])
                t_style_cmds.append(("BACKGROUND", (0, row_idx), (-1, row_idx), BLANCO))
                row_idx += 1

        # Fila Total General
        rows_tg.append([
            Paragraph("<b>TOTAL POBLACIÓN ACADÉMICA CONSOLIDADA</b>", st_th_l),
            Paragraph("", st_th),
            Paragraph(f"<b>{total_general_tg} estudiantes</b>", st_th),
        ])
        t_style_cmds.append(("BACKGROUND", (0, row_idx), (-1, row_idx), NAVY))
        t_style_cmds.append(("TEXTCOLOR", (0, row_idx), (-1, row_idx), BLANCO))
        t_style_cmds.append(("SPAN", (0, row_idx), (1, row_idx)))

        tbl_tg = Table(rows_tg, colWidths=[260, 140, 140])
        tbl_tg.setStyle(TableStyle(t_style_cmds))
        story.append(tbl_tg)
        story.append(Spacer(1, 10))

    # 6. FIRMAS INSTITUCIONALES Y NOTA LEGAL
    bloque_firmas = [
        Paragraph(
            "<b>Certificación Institucional:</b> El presente informe refleja fielmente los registros académicos "
            "consolidados en el Sistema SGETECBA al momento previo al cierre definitivo de la gestión. "
            "Una vez sellado el período, los estudiantes con inscripción regular pasan al estado <i>'Pendiente de Matrícula'</i> "
            "y los historiales de notas, asistencias y planes de cobranza quedan congelados.",
            ParagraphStyle("NotaLegal", parent=styles["Normal"], fontName="Helvetica-Oblique", fontSize=7, leading=9.5, textColor=GRIS_TEXTO),
        ),
        Spacer(1, 20),
        Table(
            [
                [
                    Paragraph("___________________________________<br/><b>DIRECCIÓN ACADÉMICA</b><br/>Tecnológico Boliviano Alemán", st_td_center),
                    Paragraph("___________________________________<br/><b>COORDINACIÓN ACADÉMICA</b><br/>Control de Estudios y Malla", st_td_center),
                    Paragraph("___________________________________<br/><b>AUDITORÍA INTERNA</b><br/>SGETECBA Validación Oficial", st_td_center),
                ]
            ],
            colWidths=[180, 180, 180],
        ),
    ]
    story.append(KeepTogether(bloque_firmas))

    # Construir documento
    doc.build(story, canvasmaker=NumberedCanvas)
    return buffer.getvalue()
