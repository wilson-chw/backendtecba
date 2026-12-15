"""
INFORME EJECUTIVO DE CIERRE DE GESTIÓN FINANCIERA — SGETECBA
=============================================================
PDF Nº 1: Reporte analítico institucional estructurado 100% en tablas.
Sin gráficos vectoriales, con montos específicos, porcentajes y estados contables.
Estructurado en 2 páginas perfectamente encuadradas:
  - Página 1: Encabezado + Balance de Población + Balance Financiero + Resumen por Carrera
  - Página 2: Matriz Analítica por Carrera + Distribución Turno/Grupo + Firmas Oficiales
"""

import io
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# ── Paleta oficial TECBA ──────────────────────────────────────────────────────
NAVY         = colors.HexColor("#0b1a30")
NAVY_LIGHT   = colors.HexColor("#1e293b")
NARANJA      = colors.HexColor("#dc661f")
NARANJA_SOFT = colors.HexColor("#ea580c")
VERDE        = colors.HexColor("#16a34a")
ROJO         = colors.HexColor("#dc2626")
AMBAR        = colors.HexColor("#d97706")
VIOLETA      = colors.HexColor("#7c3aed")
AZUL         = colors.HexColor("#2563eb")
GRIS_TEXTO   = colors.HexColor("#475569")
GRIS_OSCURO  = colors.HexColor("#334155")
GRIS_BORDE   = colors.HexColor("#cbd5e1")
GRIS_FILA    = colors.HexColor("#f8fafc")
GRIS_MEDIO   = colors.HexColor("#e2e8f0")
BLANCO       = colors.white
NEGRO        = colors.HexColor("#0f172a")

_ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
_LOGO_PATHS = [
    str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaPdf.png"),
    str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaOficial.png"),
    str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoNegro.png"),
    str(_ROOT_DIR / "frontend" / "src" / "img" / "Logo.png"),
]


def _logo_flowable(height: float = 30.0, max_width: float = 115.0):
    for path in _LOGO_PATHS:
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


def _fmt(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ── Canvas Numerado ───────────────────────────────────────────────────────────
class _NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: list = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.setFont("Helvetica", 7)
            self.setFillColor(GRIS_TEXTO)
            self.drawString(36, 16, "TECNOLÓGICO BOLIVIANO ALEMÁN · INFORME EJECUTIVO DE CIERRE DE GESTIÓN FINANCIERA")
            self.drawRightString(612 - 36, 16, f"Página {self._pageNumber} de {num_pages}")
            self.setStrokeColor(GRIS_BORDE)
            self.setLineWidth(0.4)
            self.line(36, 24, 612 - 36, 24)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)


# ── FUNCIÓN PRINCIPAL ─────────────────────────────────────────────────────────
def generar_informe_ejecutivo_cierre_pdf(datos: Dict[str, Any]) -> bytes:
    """
    Genera el PDF Nº 1 — Informe Ejecutivo de Cierre estructurado 100% en tablas.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=26,
        bottomMargin=30,
    )

    styles = getSampleStyleSheet()

    def _st(name, **kw):
        p = kw.pop("parent", styles["Normal"])
        return ParagraphStyle(name, parent=p, **kw)

    st_inst      = _st("Inst",   fontName="Helvetica-Bold", fontSize=10.5, leading=12.5, textColor=NAVY)
    st_sub       = _st("Sub",    fontName="Helvetica-Bold", fontSize=8,    leading=10,   textColor=NARANJA)
    st_meta      = _st("Meta",   fontName="Helvetica",      fontSize=6.8,  leading=8.5,  textColor=GRIS_TEXTO)
    st_section   = _st("Sec",    fontName="Helvetica-Bold", fontSize=8,    leading=10,   textColor=NAVY)
    st_th        = _st("TH",     fontName="Helvetica-Bold", fontSize=6.8,  leading=8.2,  textColor=BLANCO, alignment=1)
    st_th_l      = _st("THL",    fontName="Helvetica-Bold", fontSize=6.8,  leading=8.2,  textColor=BLANCO)
    st_td        = _st("TD",     fontName="Helvetica",      fontSize=6.5,  leading=8,    textColor=NEGRO)
    st_td_c      = _st("TDC",    fontName="Helvetica",      fontSize=6.5,  leading=8,    textColor=NEGRO, alignment=1)
    st_td_r      = _st("TDR",    fontName="Helvetica",      fontSize=6.5,  leading=8,    textColor=NEGRO, alignment=2)
    st_td_b      = _st("TDB",    fontName="Helvetica-Bold", fontSize=6.5,  leading=8,    textColor=NEGRO, alignment=1)
    st_td_navy   = _st("TDNav",  fontName="Helvetica-Bold", fontSize=6.8,  leading=8.5,  textColor=NAVY)
    st_td_verde  = _st("TDVerd", fontName="Helvetica-Bold", fontSize=6.8,  leading=8.5,  textColor=VERDE, alignment=2)
    st_td_rojo   = _st("TDRoj",  fontName="Helvetica-Bold", fontSize=6.8,  leading=8.5,  textColor=ROJO, alignment=1)
    st_td_ambar  = _st("TDAmb",  fontName="Helvetica-Bold", fontSize=6.8,  leading=8.5,  textColor=AMBAR, alignment=1)
    st_td_naranjas = _st("TDNar",fontName="Helvetica-Bold", fontSize=6.8,  leading=8.5,  textColor=NARANJA_SOFT, alignment=2)
    st_td_violeta  = _st("TDVio",fontName="Helvetica-Bold", fontSize=6.8,  leading=8.5,  textColor=VIOLETA, alignment=2)
    st_nota_legal = _st("Nota",  fontName="Helvetica-Oblique", fontSize=6.5, leading=8.5, textColor=GRIS_TEXTO)

    story: List[Any] = []

    # ═══════════════════════════════════════════════════════════════════════════
    # PÁGINA 1 — BALANCE GENERAL DE POBLACIÓN Y RECAUDACIÓN (TABLAS)
    # ═══════════════════════════════════════════════════════════════════════════

    p_info  = datos.get("periodo", {})
    resumen = datos.get("resumen_general", datos.get("resumen", {}))
    now_str = datetime.now().strftime("%d/%m/%Y %H:%M")

    # 1. ENCABEZADO INSTITUCIONAL
    logo = _logo_flowable(height=30, max_width=115)
    left_cell = [logo] if logo else [Paragraph("<b>TECBA</b>", st_inst)]

    mid_cell = [
        Paragraph("INSTITUTO TECNOLÓGICO SUPERIOR TECBA", st_inst),
        Paragraph("INFORME EJECUTIVO DE CIERRE DE GESTIÓN FINANCIERA", st_sub),
        Paragraph(
            f"<b>Período Académico:</b> {p_info.get('nombre', '—')} ({p_info.get('codigo', '—')})",
            st_meta,
        ),
    ]

    meta_box = [
        Paragraph(f"<b>Emisión:</b> {now_str}", st_meta),
        Paragraph(
            f"<b>Ciclo:</b> {'Vigente / Pre-Cierre' if p_info.get('activo') else 'Concluido / Cerrado'}",
            st_meta,
        ),
        Paragraph("<b>Tipo:</b> Balance Consolidado", st_meta),
        Paragraph("<b>Doc:</b> Informe Contable Oficial", st_meta),
    ]
    t_meta_box = Table([[meta_box]], colWidths=[140])
    t_meta_box.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, -1), GRIS_FILA),
        ("BOX",          (0, 0), (-1, -1), 0.6, GRIS_BORDE),
        ("TOPPADDING",   (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 3),
        ("LEFTPADDING",  (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))

    hdr = Table([[left_cell, mid_cell, t_meta_box]], colWidths=[115, 285, 140])
    hdr.setStyle(TableStyle([
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",   (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 3),
        ("LEFTPADDING",  (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("LINEBELOW",    (0, 0), (-1, -1), 1.5, NARANJA),
    ]))
    story.append(hdr)
    story.append(Spacer(1, 5))

    # Variables de población
    t_est    = int(resumen.get("total_estudiantes", 0))
    t_ins    = int(resumen.get("total_inscriptos", resumen.get("inscritos", 0)))
    t_aba    = int(resumen.get("total_abandonos", resumen.get("abandonos", 0)))
    t_con    = int(resumen.get("total_congelados", resumen.get("congelados", 0)))
    t_lic    = int(resumen.get("total_licencias", resumen.get("licencias", 0)))
    t_bec    = int(resumen.get("total_becados", resumen.get("becados", 0)))
    retencion_pct = round(t_ins / t_est * 100, 1) if t_est > 0 else 0.0

    # Variables financieras
    t_plan_total = float(resumen.get("total_proyectado", resumen.get("total_plan", 0)))
    t_pagado     = float(resumen.get("total_ingresos_recaudados", resumen.get("total_pagado", 0)))
    t_saldo      = float(resumen.get("total_deuda_pendiente", resumen.get("saldo", 0)))
    t_becas      = float(resumen.get("total_becas_otorgadas", resumen.get("total_beca", 0)))
    pct_cobranza = round(t_pagado / t_plan_total * 100, 1) if t_plan_total > 0 else 0.0
    pct_deuda    = round(t_saldo / t_plan_total * 100, 1) if t_plan_total > 0 else 0.0

    # ═══════════════════════════════════════════════════════════════════════════
    # 2. SECCIÓN 1 — TABLA DE BALANCE DE POBLACIÓN ESTUDIANTIL
    # ═══════════════════════════════════════════════════════════════════════════
    story.append(Paragraph("SECCIÓN 1 — BALANCE DE POBLACIÓN ESTUDIANTIL", st_section))
    story.append(Spacer(1, 2))

    rows_pop = [
        [
            Paragraph("<b>CONDICIÓN ACADÉMICA</b>", st_th_l),
            Paragraph("<b>ALUMNOS</b>", st_th),
            Paragraph("<b>% PARTICIPACIÓN</b>", st_th),
            Paragraph("<b>TRATAMIENTO CONTABLE / ESTADO EN CAJA</b>", st_th_l),
        ],
        [
            Paragraph("<b>Inscriptos Regulares Activos</b>", st_td),
            Paragraph(f"<font color='#16a34a'><b>{t_ins - t_bec}</b></font>", _st("PI", parent=st_td_c, fontName="Helvetica-Bold", textColor=VERDE)),
            Paragraph(f"<b>{(t_ins - t_bec)/t_est*100:.1f}%</b>" if t_est > 0 else "0.0%", st_td_c),
            Paragraph("Servicio académico activo; genera compromiso y recaudación regular", st_td),
        ],
        [
            Paragraph("<b>Estudiantes Becados (Parcial / Total)</b>", st_td),
            Paragraph(f"<font color='#7c3aed'><b>{t_bec}</b></font>", _st("PB", parent=st_td_c, fontName="Helvetica-Bold", textColor=VIOLETA)),
            Paragraph(f"<b>{t_bec/t_est*100:.1f}%</b>" if t_est > 0 else "0.0%", st_td_c),
            Paragraph("Subsidio institucional formal; arancel descontado", st_td),
        ],
        [
            Paragraph("<b>Deserción / Abandono de Carrera</b>", st_td),
            Paragraph(f"<font color='#dc2626'><b>{t_aba}</b></font>", _st("PA", parent=st_td_c, fontName="Helvetica-Bold", textColor=ROJO)),
            Paragraph(f"<b>{t_aba/t_est*100:.1f}%</b>" if t_est > 0 else "0.0%", st_td_c),
            Paragraph("Plan cerrado; no genera deuda activa. Pagos previos resguardados en caja", st_td),
        ],
        [
            Paragraph("<b>Congelamiento de Matrícula</b>", st_td),
            Paragraph(f"<font color='#d97706'><b>{t_con}</b></font>", _st("PC", parent=st_td_c, fontName="Helvetica-Bold", textColor=AMBAR)),
            Paragraph(f"<b>{t_con/t_est*100:.1f}%</b>" if t_est > 0 else "0.0%", st_td_c),
            Paragraph("Matrícula en pausa formal; cuotas futuras no exigibles para arqueo", st_td),
        ],
        [
            Paragraph("<b>Licencia Temporal</b>", st_td),
            Paragraph(f"<font color='#7c3aed'><b>{t_lic}</b></font>", _st("PL", parent=st_td_c, fontName="Helvetica-Bold", textColor=VIOLETA)),
            Paragraph(f"<b>{t_lic/t_est*100:.1f}%</b>" if t_est > 0 else "0.0%", st_td_c),
            Paragraph("Permiso temporal con fecha de retorno; no genera mora mientras esté vigente", st_td),
        ],
        [
            Paragraph("<b>TOTAL POBLACIÓN EVALUADA</b>", _st("TP1", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO)),
            Paragraph(f"<b>{t_est}</b>", _st("TP2", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=1)),
            Paragraph("<b>100.0%</b>", _st("TP3", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=1)),
            Paragraph(f"<b>Tasa de Retención Académica: {retencion_pct}%</b>", _st("TP4", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO)),
        ]
    ]

    # Anchos exactos para 540 pt: 170 + 50 + 75 + 245 = 540 pt
    tbl_pop = Table(rows_pop, colWidths=[170, 50, 75, 245])
    tbl_pop.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR",    (0, 0), (-1, 0), BLANCO),
        ("BOX",          (0, 0), (-1, -1), 0.7, GRIS_BORDE),
        ("INNERGRID",    (0, 0), (-1, -1), 0.3, GRIS_BORDE),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",   (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 2),
        ("LEFTPADDING",  (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [BLANCO, GRIS_FILA]),
        ("BACKGROUND",   (0, -1), (-1, -1), NAVY_LIGHT),
        ("LINEABOVE",    (0, -1), (-1, -1), 1, NARANJA),
    ]))
    story.append(tbl_pop)
    story.append(Spacer(1, 5))

    # ═══════════════════════════════════════════════════════════════════════════
    # 3. SECCIÓN 2 — TABLA DE BALANCE FINANCIERO Y CONCILIACIÓN
    # ═══════════════════════════════════════════════════════════════════════════
    story.append(Paragraph("SECCIÓN 2 — BALANCE FINANCIERO CONSOLIDADO Y CONCILIACIÓN DE CAJA", st_section))
    story.append(Spacer(1, 2))

    rows_fin_resumen = [
        [
            Paragraph("<b>CONCEPTO FINANCIERO</b>", st_th_l),
            Paragraph("<b>MONTO EN BOLIVIANOS (Bs)</b>", st_th),
            Paragraph("<b>% DEL PLAN</b>", st_th),
            Paragraph("<b>DEFINICIÓN / CONCILIACIÓN CONTABLE</b>", st_th_l),
        ],
        [
            Paragraph("<b>Total Plan Contratado (Proyectado)</b>", st_td),
            Paragraph(f"<b>Bs {_fmt(t_plan_total)}</b>", st_td_r),
            Paragraph("100.0%", st_td_c),
            Paragraph("Suma total de cuotas y aranceles pactados al inicio del período", st_td),
        ],
        [
            Paragraph("<b>Ingresos Efectivos Recaudados en Caja</b>", st_td),
            Paragraph(f"<font color='#16a34a'><b>Bs {_fmt(t_pagado)}</b></font>", st_td_verde),
            Paragraph(f"<b><font color='#16a34a'>{pct_cobranza}%</font></b>", st_td_c),
            Paragraph("Dinero efectivamente ingresado en caja institucional a la fecha", st_td),
        ],
        [
            Paragraph("<b>Becas y Subsidios Otorgados</b>", st_td),
            Paragraph(f"<font color='#7c3aed'><b>Bs {_fmt(t_becas)}</b></font>", st_td_violeta),
            Paragraph(f"<b>{t_becas/t_plan_total*100:.1f}%</b>" if t_plan_total > 0 else "0.0%", st_td_c),
            Paragraph("Descuentos arancelarios y becas institucionales aprobadas", st_td),
        ],
        [
            Paragraph("<b>Saldo Deudor Exigible (Deuda Real Activa)</b>", st_td),
            Paragraph(f"<font color='#dc2626'><b>Bs {_fmt(t_saldo)}</b></font>", st_td_naranjas),
            Paragraph(f"<b><font color='#dc2626'>{pct_deuda}%</font></b>", st_td_c),
            Paragraph("Cartera morosa vigente (Excluye abandonos y congelados)", st_td),
        ],
        [
            Paragraph("<b>BALANCE Y EFICACIA DE COBRANZA</b>", _st("BF1", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO)),
            Paragraph(f"<font color='#86efac'><b>{pct_cobranza}% Cobrado</b></font>", _st("BF2", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=VERDE, alignment=2)),
            Paragraph(f"<font color='#fca5a5'><b>{pct_deuda}% Pend.</b></font>", _st("BF3", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=ROJO, alignment=1)),
            Paragraph("<b>Estado de Cartera: Pre-Cierre en Conciliación Normal</b>", _st("BF4", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO)),
        ]
    ]

    # Anchos exactos para 540 pt: 170 + 105 + 55 + 210 = 540 pt
    tbl_fin_resumen = Table(rows_fin_resumen, colWidths=[170, 105, 55, 210])
    tbl_fin_resumen.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR",    (0, 0), (-1, 0), BLANCO),
        ("BOX",          (0, 0), (-1, -1), 0.7, GRIS_BORDE),
        ("INNERGRID",    (0, 0), (-1, -1), 0.3, GRIS_BORDE),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",   (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 2),
        ("LEFTPADDING",  (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [BLANCO, GRIS_FILA]),
        ("BACKGROUND",   (0, -1), (-1, -1), NAVY_LIGHT),
        ("LINEABOVE",    (0, -1), (-1, -1), 1, NARANJA),
    ]))
    story.append(tbl_fin_resumen)
    story.append(Spacer(1, 5))

    # ═══════════════════════════════════════════════════════════════════════════
    # 4. SECCIÓN 3 — TABLA RESUMEN POR CARRERA (REEMPLAZA LOS GRÁFICOS)
    # ═══════════════════════════════════════════════════════════════════════════
    story.append(Paragraph("SECCIÓN 3 — RESUMEN FINANCIERO Y DE COBRANZA POR CARRERA", st_section))
    story.append(Spacer(1, 2))

    carreras_list = datos.get("carreras", [])

    rows_carr_sum = [
        [
            Paragraph("<b>CARRERA PROFESIONAL</b>", st_th_l),
            Paragraph("<b>ALUMNOS</b>", st_th),
            Paragraph("<b>PLAN TOTAL (Bs)</b>", st_th),
            Paragraph("<b>RECAUDADO (Bs)</b>", st_th),
            Paragraph("<b>DEUDA REAL (Bs)</b>", st_th),
            Paragraph("<b>% COBRADO</b>", st_th),
            Paragraph("<b>ESTADO CARTERA</b>", st_th),
        ]
    ]

    for c in carreras_list:
        c_tot  = int(c.get("total", c.get("total_estudiantes", 0)))
        c_plan = float(c.get("total_plan", 0))
        c_pag  = float(c.get("total_pagado", 0))
        c_sal  = float(c.get("deuda_real", c.get("saldo", 0)))
        c_pct  = round(c_pag / c_plan * 100, 1) if c_plan > 0 else 0.0

        if c_pct >= 90:
            sem_color = VERDE
            sem_lbl = "Cobranza Óptima"
        elif c_pct >= 50:
            sem_color = AMBAR
            sem_lbl = "Cobranza Media"
        elif c_pct > 0:
            sem_color = NARANJA_SOFT
            sem_lbl = "Cobranza Parcial"
        else:
            sem_color = ROJO
            sem_lbl = "Sin Recaudación"

        rows_carr_sum.append([
            Paragraph(f"<b>{c.get('carrera_nombre', '—')}</b>", st_td),
            Paragraph(str(c_tot), st_td_c),
            Paragraph(_fmt(c_plan), st_td_r),
            Paragraph(f"<font color='#16a34a'>{_fmt(c_pag)}</font>", st_td_verde),
            Paragraph(f"<font color='#dc2626'><b>{_fmt(c_sal)}</b></font>", st_td_naranjas),
            Paragraph(f"<b>{c_pct}%</b>", st_td_b),
            Paragraph(f"<b><font color='{sem_color.hexval()}'>{sem_lbl}</font></b>", st_td_c),
        ])

    # Fila total
    rows_carr_sum.append([
        Paragraph("<b>TOTAL INSTITUCIONAL</b>", _st("TCT1", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO)),
        Paragraph(f"<b>{t_est}</b>", _st("TCT2", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=1)),
        Paragraph(f"<b>{_fmt(t_plan_total)}</b>", _st("TCT3", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=2)),
        Paragraph(f"<font color='#86efac'><b>{_fmt(t_pagado)}</b></font>", _st("TCT4", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=VERDE, alignment=2)),
        Paragraph(f"<font color='#fca5a5'><b>Bs {_fmt(t_saldo)}</b></font>", _st("TCT5", fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=ROJO, alignment=2)),
        Paragraph(f"<b>{pct_cobranza}%</b>", _st("TCT6", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=1)),
        Paragraph("<b>Consolidado</b>", _st("TCT7", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=1)),
    ])

    # Anchos exactos para 540 pt: 140 + 40 + 75 + 75 + 75 + 65 + 70 = 540 pt
    tbl_carr_sum = Table(rows_carr_sum, colWidths=[140, 40, 75, 75, 75, 65, 70])
    tbl_carr_sum.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR",    (0, 0), (-1, 0), BLANCO),
        ("BOX",          (0, 0), (-1, -1), 0.7, GRIS_BORDE),
        ("INNERGRID",    (0, 0), (-1, -1), 0.3, GRIS_BORDE),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",   (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 2),
        ("LEFTPADDING",  (0, 0), (-1, -1), 2.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [BLANCO, GRIS_FILA]),
        ("BACKGROUND",   (0, -1), (-1, -1), NAVY_LIGHT),
        ("LINEABOVE",    (0, -1), (-1, -1), 1, NARANJA),
    ]))
    story.append(tbl_carr_sum)

    # ═══════════════════════════════════════════════════════════════════════════
    # SALTO DE PÁGINA LIMPIO — Sección 4 y 5 en Página 2
    # ═══════════════════════════════════════════════════════════════════════════
    story.append(PageBreak())

    # ═══════════════════════════════════════════════════════════════════════════
    # PÁGINA 2 — MATRIZ POR CARRERA, TURNO/GRUPO Y FIRMAS
    # ═══════════════════════════════════════════════════════════════════════════

    hdr_p2 = Table(
        [[
            Paragraph("<b>INSTITUTO TECNOLÓGICO SUPERIOR TECBA</b> · Detalle por Carrera y Turno", st_meta),
            Paragraph(f"Período: {p_info.get('codigo', '—')} · {p_info.get('nombre', '—')}", _st("M2R", fontName="Helvetica", fontSize=6.8, leading=8.5, textColor=GRIS_TEXTO, alignment=2)),
        ]],
        colWidths=[340, 200]
    )
    hdr_p2.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.8, GRIS_BORDE),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(hdr_p2)
    story.append(Spacer(1, 6))

    # SECCIÓN 4 — MATRIZ COMPLETA POR CARRERA
    story.append(Paragraph("SECCIÓN 4 — BALANCE FINANCIERO POR CARRERA PROFESIONAL", st_section))
    story.append(Spacer(1, 2))

    rows_fin = [
        [
            Paragraph("<b>CARRERA</b>", st_th_l),
            Paragraph("<b>TOTAL</b>", st_th),
            Paragraph("<b>INSC.</b>", st_th),
            Paragraph("<b>BECA</b>", st_th),
            Paragraph("<b>ABAN.</b>", st_th),
            Paragraph("<b>CONG.</b>", st_th),
            Paragraph("<b>PLAN (Bs)</b>", st_th),
            Paragraph("<b>RECAUDADO</b>", st_th),
            Paragraph("<b>BECAS</b>", st_th),
            Paragraph("<b>DEUDA REAL</b>", st_th),
            Paragraph("<b>% COB.</b>", st_th),
        ]
    ]

    tot_plan_sum = 0.0
    tot_pag_sum  = 0.0
    tot_bec_sum  = 0.0
    tot_sal_sum  = 0.0
    tot_est_sum  = 0
    tot_ins_sum  = 0
    tot_bec_e    = 0
    tot_aba_sum  = 0
    tot_con_sum  = 0

    for c in carreras_list:
        c_tot   = int(c.get("total", c.get("total_estudiantes", 0)))
        c_ins   = int(c.get("inscritos", 0))
        c_bec   = int(c.get("becados", 0))
        c_aba   = int(c.get("abandonos", 0))
        c_con   = int(c.get("congelados", 0))
        c_plan  = float(c.get("total_plan", 0))
        c_pag   = float(c.get("total_pagado", 0))
        c_becs  = float(c.get("total_beca", 0))
        c_sal   = float(c.get("deuda_real", c.get("saldo", 0)))
        c_pct   = round(c_pag / c_plan * 100, 1) if c_plan > 0 else 0.0

        tot_est_sum += c_tot
        tot_ins_sum += c_ins
        tot_bec_e   += c_bec
        tot_aba_sum += c_aba
        tot_con_sum += c_con
        tot_plan_sum += c_plan
        tot_pag_sum  += c_pag
        tot_bec_sum  += c_becs
        tot_sal_sum  += c_sal

        rows_fin.append([
            Paragraph(f"<b>{c.get('carrera_nombre', '—')}</b>", st_td),
            Paragraph(str(c_tot), st_td_c),
            Paragraph(f"<font color='#16a34a'><b>{c_ins}</b></font>", st_td_verde),
            Paragraph(f"<font color='#7c3aed'>{c_bec}</font>", st_td_violeta if c_bec else st_td_c),
            Paragraph(f"<font color='#dc2626'>{c_aba}</font>" if c_aba else "0", st_td_rojo if c_aba else st_td_c),
            Paragraph(f"<font color='#d97706'>{c_con}</font>" if c_con else "0", st_td_ambar if c_con else st_td_c),
            Paragraph(_fmt(c_plan), st_td_r),
            Paragraph(f"<font color='#16a34a'>{_fmt(c_pag)}</font>", st_td_verde),
            Paragraph(f"<font color='#7c3aed'>{_fmt(c_becs)}</font>" if c_becs else "—", st_td_violeta if c_becs else st_td_c),
            Paragraph(f"<font color='#dc2626'><b>{_fmt(c_sal)}</b></font>", st_td_naranjas),
            Paragraph(f"<b>{c_pct}%</b>", st_td_b),
        ])

    # Fila total
    pct_tot = round(tot_pag_sum / tot_plan_sum * 100, 1) if tot_plan_sum > 0 else 0.0
    rows_fin.append([
        Paragraph("<b>TOTAL INSTITUCIONAL</b>", st_td_navy),
        Paragraph(f"<b>{tot_est_sum}</b>", st_td_b),
        Paragraph(f"<font color='#16a34a'><b>{tot_ins_sum}</b></font>", st_td_verde),
        Paragraph(f"<font color='#7c3aed'><b>{tot_bec_e}</b></font>", st_td_violeta),
        Paragraph(f"<font color='#dc2626'><b>{tot_aba_sum}</b></font>", st_td_rojo),
        Paragraph(f"<font color='#d97706'><b>{tot_con_sum}</b></font>", st_td_ambar),
        Paragraph(f"<b>{_fmt(tot_plan_sum)}</b>", st_td_r),
        Paragraph(f"<font color='#16a34a'><b>{_fmt(tot_pag_sum)}</b></font>", st_td_verde),
        Paragraph(f"<font color='#7c3aed'><b>{_fmt(tot_bec_sum)}</b></font>", st_td_violeta),
        Paragraph(f"<font color='#dc2626'><b>{_fmt(tot_sal_sum)}</b></font>", st_td_naranjas),
        Paragraph(f"<b>{pct_tot}%</b>", st_td_b),
    ])

    fin_col_ws = [112, 34, 32, 28, 32, 32, 58, 60, 46, 60, 46]
    tbl_fin = Table(rows_fin, colWidths=fin_col_ws)
    tbl_fin.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR",    (0, 0), (-1, 0), BLANCO),
        ("BOX",          (0, 0), (-1, -1), 0.7, GRIS_BORDE),
        ("INNERGRID",    (0, 0), (-1, -1), 0.3, GRIS_BORDE),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",   (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 2.5),
        ("LEFTPADDING",  (0, 0), (-1, -1), 1.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [BLANCO, GRIS_FILA]),
        ("BACKGROUND",   (0, -1), (-1, -1), colors.HexColor("#f1f5f9")),
        ("LINEABOVE",    (0, -1), (-1, -1), 1.2, NAVY),
    ]))
    story.append(tbl_fin)
    story.append(Spacer(1, 8))

    # SECCIÓN 5 — DISTRIBUCIÓN POR CARRERA, TURNO Y GRUPO
    turnos_grupos = datos.get("turnos_grupos", [])
    if turnos_grupos:
        story.append(Paragraph("SECCIÓN 5 — DISTRIBUCIÓN POR CARRERA, TURNO Y GRUPO", st_section))
        story.append(Spacer(1, 2))

        carr_grp: Dict[str, list] = {}
        for tg in turnos_grupos:
            cname = tg.get("carrera_nombre") or "Sin Carrera"
            carr_grp.setdefault(cname, []).append(tg)

        rows_tg = [
            [
                Paragraph("<b>CARRERA / TURNO</b>", st_th_l),
                Paragraph("<b>GRUPO / PARALELO</b>", st_th),
                Paragraph("<b>INSCRIPTOS</b>", st_th),
                Paragraph("<b>ABANDONOS</b>", st_th),
                Paragraph("<b>TOTAL</b>", st_th),
            ]
        ]
        tg_cmds = [
            ("BACKGROUND",   (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR",    (0, 0), (-1, 0), BLANCO),
            ("BOX",          (0, 0), (-1, -1), 0.7, GRIS_BORDE),
            ("INNERGRID",    (0, 0), (-1, -1), 0.3, GRIS_BORDE),
            ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING",   (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING",(0, 0), (-1, -1), 2),
        ]
        row_i = 1
        total_gral = 0
        for cname, grupos in sorted(carr_grp.items(), key=lambda x: -sum(g.get("total", 0) for g in x[1])):
            subtotal = sum(g.get("total", 0) for g in grupos)
            total_gral += subtotal
            rows_tg.append([
                Paragraph(f"<b>{cname.upper()}</b>", st_td_navy),
                Paragraph(f"<i>{len(grupos)} grupo(s)</i>", st_td_c),
                Paragraph("", st_td_c),
                Paragraph("", st_td_c),
                Paragraph(f"<b>{subtotal}</b>", st_td_b),
            ])
            tg_cmds.append(("BACKGROUND", (0, row_i), (-1, row_i), GRIS_MEDIO))
            tg_cmds.append(("LINEABOVE",  (0, row_i), (-1, row_i), 0.8, NAVY))
            row_i += 1
            for g in sorted(grupos, key=lambda x: (x.get("turno_nombre", ""), x.get("grupo_codigo", ""))):
                t_nom = (g.get("turno_nombre") or "Sin Turno").replace("Sin Turno", "Por Asignar")
                g_cod = str(g.get("grupo_codigo") or "—").strip()
                g_lbl = g_cod if g_cod.lower().startswith("grupo") or g_cod in ("—", "") else f"Grupo {g_cod}"
                g_ins = int(g.get("inscritos", g.get("total", 0)))
                g_aba = int(g.get("abandonos", 0))
                g_tot = int(g.get("total", 0))
                rows_tg.append([
                    Paragraph(f"  · Turno {t_nom}", st_td),
                    Paragraph(g_lbl, st_td_c),
                    Paragraph(f"<font color='#16a34a'>{g_ins}</font>", st_td_verde),
                    Paragraph(f"<font color='#dc2626'>{g_aba}</font>" if g_aba else "0", st_td_rojo if g_aba else st_td_c),
                    Paragraph(str(g_tot), st_td_c),
                ])
                tg_cmds.append(("BACKGROUND", (0, row_i), (-1, row_i), BLANCO))
                row_i += 1

        rows_tg.append([
            Paragraph("<b>TOTAL POBLACIÓN ACADÉMICA CONSOLIDADA</b>", st_th_l),
            Paragraph("", st_th),
            Paragraph("", st_th),
            Paragraph("", st_th),
            Paragraph(f"<b>{total_gral}</b>", st_th),
        ])
        tg_cmds.append(("BACKGROUND", (0, row_i), (-1, row_i), NAVY))
        tg_cmds.append(("TEXTCOLOR",  (0, row_i), (-1, row_i), BLANCO))
        tg_cmds.append(("SPAN",       (0, row_i), (3, row_i)))

        tbl_tg = Table(rows_tg, colWidths=[210, 110, 75, 75, 70])
        tbl_tg.setStyle(TableStyle(tg_cmds))
        story.append(tbl_tg)
        story.append(Spacer(1, 8))

    # SECCIÓN 6 — NOTA INSTITUCIONAL Y FIRMAS
    story.append(KeepTogether([
        Paragraph(
            "<b>Nota de Arqueo Institucional:</b> El presente informe refleja los registros consolidados en el "
            "Sistema SGETECBA al momento del pre-cierre financiero. La <i>Deuda Real Activa</i> excluye "
            "saldos de estudiantes en estado Abandono o Congelado, cuyo servicio académico fue rescindido o pausado. "
            "Los pagos históricos de estudiantes egresados quedan resguardados en el historial de cobranza.",
            st_nota_legal,
        ),
        Spacer(1, 16),
        Table(
            [[
                Paragraph("___________________________________<br/><b>DIRECCIÓN ACADÉMICA</b><br/>Tecnológico Boliviano Alemán", st_td_c),
                Paragraph("___________________________________<br/><b>COORDINACIÓN ACADÉMICA</b><br/>Control de Estudios y Malla", st_td_c),
                Paragraph("___________________________________<br/><b>ADMINISTRACIÓN DE CAJA</b><br/>SGETECBA Validación Oficial", st_td_c),
            ]],
            colWidths=[180, 180, 180],
        ),
    ]))

    doc.build(story, canvasmaker=_NumberedCanvas)
    return buffer.getvalue()
