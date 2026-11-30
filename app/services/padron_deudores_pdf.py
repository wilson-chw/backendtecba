"""
PADRÓN OFICIAL DE DEUDORES — GESTIÓN ACADÉMICA — SGETECBA
=========================================================
PDF Nº 2: Listado oficial de estudiantes con saldo pendiente,
agrupado jerárquicamente por Carrera → Turno → Grupo.
100% basado en tablas profesionales con montos exactos y específicos.
Sin gráficos vectoriales para máxima legibilidad y precisión contable.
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
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# ── Paleta corporativa TECBA ──────────────────────────────────────────────────
NAVY         = colors.HexColor("#0b1a30")
NAVY_LIGHT   = colors.HexColor("#1e293b")
NARANJA      = colors.HexColor("#dc661f")
NARANJA_SOFT = colors.HexColor("#ea580c")
VERDE        = colors.HexColor("#16a34a")
ROJO         = colors.HexColor("#dc2626")
AMBAR        = colors.HexColor("#d97706")
VIOLETA      = colors.HexColor("#7c3aed")
AZUL_FONDO   = colors.HexColor("#eff6ff")
GRIS_TEXTO   = colors.HexColor("#475569")
GRIS_OSCURO  = colors.HexColor("#334155")
GRIS_BORDE   = colors.HexColor("#cbd5e1")
GRIS_FILA    = colors.HexColor("#f8fafc")
GRIS_MEDIO   = colors.HexColor("#e2e8f0")
GRIS_TURNO   = colors.HexColor("#f1f5f9")
BLANCO       = colors.white
NEGRO        = colors.HexColor("#0f172a")

_ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
_LOGO_PATHS = [
    str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaPdf.png"),
    str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaOficial.png"),
    str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoNegro.png"),
    str(_ROOT_DIR / "frontend" / "src" / "img" / "Logo.png"),
]


def _logo_flowable(height: float = 32.0, max_width: float = 120.0):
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


# ── Canvas Numerado Institucional ─────────────────────────────────────────────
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
            self.drawString(36, 16, "INSTITUTO TECNOLÓGICO SUPERIOR TECBA · PADRÓN OFICIAL DE DEUDORES — AUDITORÍA CONTABLE")
            self.drawRightString(612 - 36, 16, f"Página {self._pageNumber} de {num_pages}")
            self.setStrokeColor(GRIS_BORDE)
            self.setLineWidth(0.4)
            self.line(36, 24, 612 - 36, 24)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)


# ── FUNCIÓN PRINCIPAL ─────────────────────────────────────────────────────────
def generar_padron_deudores_pdf(datos: Dict[str, Any]) -> bytes:
    """
    Genera el PDF Nº 2 — Padrón Oficial de Deudores estructurado 100% en tablas.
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
        return ParagraphStyle(name, parent=styles["Normal"], **kw)

    st_inst_top = _st("ITop", fontName="Helvetica-Bold", fontSize=8,    leading=10, textColor=NARANJA)
    st_titulo   = _st("Tit",  fontName="Helvetica-Bold", fontSize=13,   leading=15, textColor=NAVY)
    st_sub      = _st("Sub",  fontName="Helvetica",      fontSize=7.5,  leading=9.5, textColor=GRIS_TEXTO)
    st_meta     = _st("M",    fontName="Helvetica",      fontSize=6.8,  leading=8.5, textColor=GRIS_TEXTO)
    st_section  = _st("Sec",  fontName="Helvetica-Bold", fontSize=8,    leading=10, textColor=NAVY)
    st_th       = _st("TH",   fontName="Helvetica-Bold", fontSize=6.8,  leading=8.2, textColor=BLANCO, alignment=1)
    st_th_l     = _st("THL",  fontName="Helvetica-Bold", fontSize=6.8,  leading=8.2, textColor=BLANCO)
    st_td       = _st("TD",   fontName="Helvetica",      fontSize=6.5,  leading=8,   textColor=NEGRO)
    st_td_c     = _st("TDC",  fontName="Helvetica",      fontSize=6.5,  leading=8,   textColor=NEGRO, alignment=1)
    st_td_r     = _st("TDR",  fontName="Helvetica",      fontSize=6.5,  leading=8,   textColor=NEGRO, alignment=2)
    st_td_b     = _st("TDB",  fontName="Helvetica-Bold", fontSize=6.5,  leading=8,   textColor=NEGRO, alignment=1)
    st_td_navy  = _st("TDN",  fontName="Helvetica-Bold", fontSize=7,    leading=9,   textColor=NAVY)
    st_td_naranjas = _st("TDNar", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=NARANJA_SOFT, alignment=2)
    st_td_verde = _st("TDV",  fontName="Helvetica-Bold", fontSize=6.8,  leading=8.5, textColor=VERDE, alignment=2)
    st_td_violeta = _st("TDVio", fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=VIOLETA, alignment=2)
    st_badge_reg = _st("BR", fontName="Helvetica", fontSize=6, leading=7.5, textColor=GRIS_OSCURO, alignment=1)
    st_badge_bec = _st("BB", fontName="Helvetica-Bold", fontSize=6, leading=7.5, textColor=VIOLETA, alignment=1)
    st_nota     = _st("Not",  fontName="Helvetica-Oblique", fontSize=6.5, leading=8.5, textColor=GRIS_TEXTO)

    story: List[Any] = []

    # ═══════════════════════════════════════════════════════════════════════════
    # 1. ENCABEZADO INSTITUCIONAL
    # ═══════════════════════════════════════════════════════════════════════════
    p_info  = datos.get("periodo", {})
    now_str = datetime.now().strftime("%d/%m/%Y %H:%M")

    logo = _logo_flowable(height=32, max_width=115)
    left_cell = [logo] if logo else [Paragraph("<b>TECBA</b>", st_titulo)]

    mid_cell = [
        Paragraph("INSTITUTO TECNOLÓGICO SUPERIOR TECBA", st_inst_top),
        Paragraph("PADRÓN OFICIAL DE DEUDORES", st_titulo),
        Paragraph(
            f"<b>Gestión Contable & Control de Cartera</b> · Período: <b>{p_info.get('nombre', '—')}</b> ({p_info.get('codigo', '—')})",
            st_sub,
        ),
    ]

    meta_box = [
        Paragraph(f"<b>Emisión:</b> {now_str}", st_meta),
        Paragraph("<b>Estado:</b> Consulta Pre-Cierre", st_meta),
        Paragraph("<b>Alcance:</b> Inscriptos con saldo", st_meta),
        Paragraph("<b>Doc:</b> Oficial Contable", st_meta),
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

    # ═══════════════════════════════════════════════════════════════════════════
    # 2. TABLA DE RESUMEN EJECUTIVO (KPIs)
    # ═══════════════════════════════════════════════════════════════════════════
    deudores: List[Dict] = datos.get("deudores", [])
    deudores = [d for d in deudores if float(d.get("saldo", 0)) > 0.005]

    total_deudores = len(deudores)
    deuda_total = sum(float(d.get("saldo", 0)) for d in deudores)
    plan_total  = sum(float(d.get("total_plan", 0)) for d in deudores)
    pag_total   = sum(float(d.get("total_pagado", 0)) for d in deudores)
    pct_pendiente = round(deuda_total / plan_total * 100, 1) if plan_total > 0 else 0.0

    kpi = [
        [
            Paragraph("<b>ALUMNOS CON DEUDA</b>", st_td_c),
            Paragraph("<b>TOTAL PLAN ASIGNADO</b>", st_td_c),
            Paragraph("<b>PAGADO A LA FECHA</b>", st_td_c),
            Paragraph("<b>SALDO REAL EXIGIBLE</b>", st_td_c),
            Paragraph("<b>% MOROSIDAD CARTERA</b>", st_td_c),
        ],
        [
            Paragraph(f"<font size=12><b><font color='#dc2626'>{total_deudores}</font></b></font>", _st("KV", fontName="Helvetica-Bold", fontSize=12, leading=14, textColor=ROJO, alignment=1)),
            Paragraph(f"Bs <b>{_fmt(plan_total)}</b>", st_td_b),
            Paragraph(f"<font color='#16a34a'>Bs <b>{_fmt(pag_total)}</b></font>", st_td_verde),
            Paragraph(f"<font color='#dc2626'>Bs <b>{_fmt(deuda_total)}</b></font>", st_td_naranjas),
            Paragraph(f"<b><font color='#d97706'>{pct_pendiente}%</font></b>", st_td_b),
        ],
        [
            Paragraph("Inscriptos regulares activos", st_meta),
            Paragraph("Monto total contratado", st_meta),
            Paragraph("Ingreso registrado en caja", st_meta),
            Paragraph("Saldo neto por recuperar", st_meta),
            Paragraph("Proporción adeudada", st_meta),
        ]
    ]
    tbl_kpi = Table(kpi, colWidths=[108, 108, 108, 108, 108])
    tbl_kpi.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, 0), GRIS_FILA),
        ("BACKGROUND",   (0, 2), (-1, 2), GRIS_FILA),
        ("BOX",          (0, 0), (-1, -1), 0.7, GRIS_BORDE),
        ("INNERGRID",    (0, 0), (-1, -1), 0.3, GRIS_BORDE),
        ("ALIGN",        (0, 0), (-1, -1), "CENTER"),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",   (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 2),
        ("LINEBELOW",    (0, 0), (-1, 0), 0.8, GRIS_MEDIO),
    ]))
    story.append(tbl_kpi)
    story.append(Spacer(1, 5))

    # ═══════════════════════════════════════════════════════════════════════════
    # 3. TABLA DE CONSOLIDACIÓN DE DEUDA POR CARRERA (REEMPLAZA EL GRÁFICO)
    # ═══════════════════════════════════════════════════════════════════════════
    story.append(Paragraph("SECCIÓN 1 — CONSOLIDADO DE DEUDA POR CARRERA PROFESIONAL", st_section))
    story.append(Spacer(1, 2))

    # Agrupar por carrera para la tabla resumen
    carreras_summary: Dict[str, Dict[str, Any]] = {}
    for d in deudores:
        cname = d.get("carrera_nombre") or "Sin Carrera"
        if cname not in carreras_summary:
            carreras_summary[cname] = {
                "carrera_nombre": cname,
                "deudores_count": 0,
                "plan_total": 0.0,
                "pagado_total": 0.0,
                "saldo_total": 0.0,
            }
        carreras_summary[cname]["deudores_count"] += 1
        carreras_summary[cname]["plan_total"] += float(d.get("total_plan", 0))
        carreras_summary[cname]["pagado_total"] += float(d.get("total_pagado", 0))
        carreras_summary[cname]["saldo_total"] += float(d.get("saldo", 0))

    carr_sorted = sorted(carreras_summary.values(), key=lambda x: -x["saldo_total"])

    rows_res_carr = [
        [
            Paragraph("<b>CARRERA PROFESIONAL</b>", st_th_l),
            Paragraph("<b>DEUDORES</b>", st_th),
            Paragraph("<b>PLAN TOTAL (Bs)</b>", st_th),
            Paragraph("<b>PAGADO (Bs)</b>", st_th),
            Paragraph("<b>SALDO DEUDOR (Bs)</b>", st_th),
            Paragraph("<b>% MOROSIDAD</b>", st_th),
            Paragraph("<b>% DEL TOTAL DEUDA</b>", st_th),
        ]
    ]

    for c in carr_sorted:
        c_plan = c["plan_total"]
        c_pag  = c["pagado_total"]
        c_sal  = c["saldo_total"]
        c_pct_mora = (c_sal / c_plan * 100) if c_plan > 0 else 0.0
        c_part = (c_sal / deuda_total * 100) if deuda_total > 0 else 0.0

        rows_res_carr.append([
            Paragraph(f"<b>{c['carrera_nombre']}</b>", st_td),
            Paragraph(f"<b>{c['deudores_count']}</b>", st_td_c),
            Paragraph(_fmt(c_plan), st_td_r),
            Paragraph(f"<font color='#16a34a'>{_fmt(c_pag)}</font>", st_td_verde),
            Paragraph(f"<font color='#dc2626'><b>{_fmt(c_sal)}</b></font>", st_td_naranjas),
            Paragraph(f"<b>{c_pct_mora:.1f}%</b>", st_td_b),
            Paragraph(f"<b>{c_part:.1f}%</b>", st_td_c),
        ])

    # Fila total resumen
    pct_mora_gral = (deuda_total / plan_total * 100) if plan_total > 0 else 0.0
    rows_res_carr.append([
        Paragraph("<b>TOTAL INSTITUCIONAL</b>", _st("TRT", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO)),
        Paragraph(f"<b>{total_deudores}</b>", _st("TRC", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=1)),
        Paragraph(f"<b>{_fmt(plan_total)}</b>", _st("TRR", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=2)),
        Paragraph(f"<font color='#86efac'><b>{_fmt(pag_total)}</b></font>", _st("TRV", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=VERDE, alignment=2)),
        Paragraph(f"<font color='#fca5a5'><b>Bs {_fmt(deuda_total)}</b></font>", _st("TRB", fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=ROJO, alignment=2)),
        Paragraph(f"<b>{pct_mora_gral:.1f}%</b>", _st("TRP", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=1)),
        Paragraph("<b>100.0%</b>", _st("TRP2", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=1)),
    ])

    # Anchos exactos para 540 pt: 145 + 45 + 75 + 70 + 75 + 65 + 65 = 540 pt
    tbl_res_carr = Table(rows_res_carr, colWidths=[145, 45, 75, 70, 75, 65, 65])
    tbl_res_carr.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR",    (0, 0), (-1, 0), BLANCO),
        ("BOX",          (0, 0), (-1, -1), 0.7, GRIS_BORDE),
        ("INNERGRID",    (0, 0), (-1, -1), 0.3, GRIS_BORDE),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",   (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 2),
        ("LEFTPADDING",  (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [BLANCO, GRIS_FILA]),
        ("BACKGROUND",   (0, -1), (-1, -1), NAVY_LIGHT),
        ("LINEABOVE",    (0, -1), (-1, -1), 1, NARANJA),
    ]))
    story.append(tbl_res_carr)
    story.append(Spacer(1, 5))

    # ═══════════════════════════════════════════════════════════════════════════
    # 4. TABLA PRINCIPAL DEL PADRÓN: Carrera → Turno → Grupo → Estudiantes
    # ═══════════════════════════════════════════════════════════════════════════
    story.append(Paragraph("SECCIÓN 2 — PADRÓN DETALLADO DE ESTUDIANTES DEUDORES", st_section))
    story.append(Spacer(1, 2))

    # Indexar: carrera → turno → grupo → [deudores]
    jerarquia: Dict[str, Dict[str, Dict[str, List[Dict]]]] = {}
    for d in deudores:
        cname = d.get("carrera_nombre") or "Sin Carrera"
        tname = d.get("turno_nombre") or "Sin Turno"
        gname = d.get("grupo_nombre") or d.get("grupo_codigo") or "Sin Grupo"
        jerarquia.setdefault(cname, {}).setdefault(tname, {}).setdefault(gname, []).append(d)

    # Cabecera de la tabla (Ancho exacto: 540 pt)
    rows: List[List] = [
        [
            Paragraph("<b>Nº</b>", st_th),
            Paragraph("<b>ESTUDIANTE</b>", st_th_l),
            Paragraph("<b>C.I.</b>", st_th),
            Paragraph("<b>CÓDIGO</b>", st_th),
            Paragraph("<b>COND.</b>", st_th),
            Paragraph("<b>PLAN (Bs)</b>", st_th),
            Paragraph("<b>PAGADO (Bs)</b>", st_th),
            Paragraph("<b>BECA (Bs)</b>", st_th),
            Paragraph("<b>SALDO (Bs)</b>", st_th),
            Paragraph("<b>CUOTAS</b>", st_th),
            Paragraph("<b>ÚLT. PAGO</b>", st_th),
        ]
    ]

    cmds = [
        ("BACKGROUND",   (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR",    (0, 0), (-1, 0), BLANCO),
        ("BOX",          (0, 0), (-1, -1), 0.7, GRIS_BORDE),
        ("INNERGRID",    (0, 0), (-1, -1), 0.3, GRIS_BORDE),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",   (0, 0), (-1, -1), 1.8),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 1.8),
        ("LEFTPADDING",  (0, 0), (-1, -1), 1.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
    ]

    row_i = 1
    nro = 1
    total_gral_saldo = 0.0
    total_gral_plan  = 0.0
    total_gral_pag   = 0.0
    total_gral_bec   = 0.0

    # Ordenar carreras por deuda DESC
    carrera_names_sorted = sorted(
        jerarquia.keys(),
        key=lambda cn: -sum(
            float(d.get("saldo", 0))
            for turnos in jerarquia[cn].values()
            for grupos in turnos.values()
            for d in grupos
        )
    )

    for cname in carrera_names_sorted:
        turnos_dict = jerarquia[cname]

        # Calcular subtotales de carrera
        carr_saldo = sum(
            float(d.get("saldo", 0))
            for turnos in turnos_dict.values()
            for grupos in turnos.values()
            for d in grupos
        )
        carr_plan = sum(
            float(d.get("total_plan", 0))
            for turnos in turnos_dict.values()
            for grupos in turnos.values()
            for d in grupos
        )
        carr_pag = sum(
            float(d.get("total_pagado", 0))
            for turnos in turnos_dict.values()
            for grupos in turnos.values()
            for d in grupos
        )
        carr_bec = sum(
            float(d.get("total_beca", 0))
            for turnos in turnos_dict.values()
            for grupos in turnos.values()
            for d in grupos
        )
        carr_count = sum(
            len(grupos)
            for turnos in turnos_dict.values()
            for grupos in turnos.values()
        )

        total_gral_saldo += carr_saldo
        total_gral_plan  += carr_plan
        total_gral_pag   += carr_pag
        total_gral_bec   += carr_bec

        # Fila de Encabezado de Carrera
        rows.append([
            Paragraph("", st_th),
            Paragraph(f"<b>CARRERA: {cname.upper()}</b>", _st("CH", fontName="Helvetica-Bold", fontSize=7.2, leading=9, textColor=BLANCO)),
            Paragraph("", st_th),
            Paragraph("", st_th),
            Paragraph("", st_th),
            Paragraph(f"<b>{_fmt(carr_plan)}</b>", _st("CP", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=2)),
            Paragraph(f"<font color='#86efac'><b>{_fmt(carr_pag)}</b></font>", _st("CPag", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=VERDE, alignment=2)),
            Paragraph(f"<font color='#d8b4fe'>{_fmt(carr_bec) if carr_bec > 0 else '—'}</font>", _st("CB", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=VIOLETA, alignment=2)),
            Paragraph(f"<font color='#fed7aa'><b>{_fmt(carr_saldo)}</b></font>", _st("CS", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=NARANJA, alignment=2)),
            Paragraph(f"<b>{carr_count} alum.</b>", _st("CC", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=1)),
            Paragraph("", st_th),
        ])
        cmds.append(("BACKGROUND",  (0, row_i), (-1, row_i), NAVY_LIGHT))
        cmds.append(("LINEABOVE",   (0, row_i), (-1, row_i), 1, NAVY))
        row_i += 1

        # Iterar turnos
        for tname, grupos_dict in sorted(turnos_dict.items()):
            t_disp = tname if tname != "Sin Turno" else "Por Asignar"
            turno_saldo = sum(
                float(d.get("saldo", 0))
                for grupos in grupos_dict.values()
                for d in grupos
            )

            # Fila de Turno
            rows.append([
                Paragraph("", st_td_c),
                Paragraph(f"▸ <b>Turno:</b> {t_disp}", _st("TurnH", fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=NAVY)),
                Paragraph("", st_td_c),
                Paragraph("", st_td_c),
                Paragraph("", st_td_c),
                Paragraph("", st_td_r),
                Paragraph("", st_td_r),
                Paragraph("", st_td_r),
                Paragraph(f"<font color='#dc661f'>{_fmt(turno_saldo)}</font>", _st("TS", fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=NARANJA, alignment=2)),
                Paragraph("", st_td_c),
                Paragraph("", st_td_c),
            ])
            cmds.append(("BACKGROUND", (0, row_i), (-1, row_i), GRIS_TURNO))
            row_i += 1

            # Iterar grupos
            for gname, grupo_deudores in sorted(grupos_dict.items()):
                g_lbl = gname if gname.lower().startswith("grupo") or gname in ("Sin Grupo", "—", "") else f"Grupo {gname}"
                grupo_saldo = sum(float(d.get("saldo", 0)) for d in grupo_deudores)
                grupo_pag   = sum(float(d.get("total_pagado", 0)) for d in grupo_deudores)

                # Fila de Grupo
                rows.append([
                    Paragraph("", st_td_c),
                    Paragraph(f"      • {g_lbl} ({len(grupo_deudores)} alumno{'s' if len(grupo_deudores) > 1 else ''})", _st("GH", fontName="Helvetica", fontSize=6.2, leading=7.5, textColor=GRIS_OSCURO)),
                    Paragraph("", st_td_c),
                    Paragraph("", st_td_c),
                    Paragraph("", st_td_c),
                    Paragraph("", st_td_r),
                    Paragraph(f"<font color='#16a34a'>{_fmt(grupo_pag)}</font>", _st("GP", fontName="Helvetica", fontSize=6.2, leading=7.5, textColor=VERDE, alignment=2)),
                    Paragraph("", st_td_r),
                    Paragraph(f"<font color='#dc661f'><b>{_fmt(grupo_saldo)}</b></font>", _st("GS", fontName="Helvetica-Bold", fontSize=6.2, leading=7.5, textColor=NARANJA, alignment=2)),
                    Paragraph(f"{len(grupo_deudores)}", st_td_c),
                    Paragraph("", st_td_c),
                ])
                cmds.append(("BACKGROUND",  (0, row_i), (-1, row_i), colors.HexColor("#fafafa")))
                cmds.append(("LINEABOVE",   (0, row_i), (-1, row_i), 0.3, colors.HexColor("#e2e8f0")))
                row_i += 1

                # Filas de cada estudiante
                grupo_deudores_sorted = sorted(
                    grupo_deudores,
                    key=lambda d: (-(float(d.get("saldo", 0))), d.get("nombre_completo", ""))
                )
                for idx, d in enumerate(grupo_deudores_sorted):
                    cond = (d.get("condicion") or "REGULAR").upper()
                    cond_lbl = "Becado" if cond in ("BECADO", "BECADO_INSTITUCIONAL") else "Regular"
                    cond_style = st_badge_bec if cond != "REGULAR" else st_badge_reg

                    t_plan = float(d.get("total_plan", 0))
                    t_pag  = float(d.get("total_pagado", 0))
                    t_bec  = float(d.get("total_beca", 0))
                    t_sal  = float(d.get("saldo", 0))
                    c_pag  = int(d.get("cuotas_pagadas", 0))
                    c_tot  = int(d.get("cuotas_total", 0))
                    ultimo = str(d.get("ultimo_pago") or "Sin cobros")
                    if len(ultimo) > 10:
                        ultimo = ultimo[:10]

                    rows.append([
                        Paragraph(str(nro), st_td_c),
                        Paragraph(f"<b>{d.get('nombre_completo', '—')}</b>", st_td),
                        Paragraph(d.get("cedula_identidad") or "—", st_td_c),
                        Paragraph(d.get("codigo_estudiante") or "—", st_td_c),
                        Paragraph(cond_lbl, cond_style),
                        Paragraph(_fmt(t_plan), st_td_r),
                        Paragraph(f"<font color='#16a34a'>{_fmt(t_pag)}</font>", st_td_verde),
                        Paragraph(f"<font color='#7c3aed'>{_fmt(t_bec)}</font>" if t_bec > 0 else "—", st_td_violeta if t_bec > 0 else st_td_c),
                        Paragraph(f"<font color='#dc2626'><b>{_fmt(t_sal)}</b></font>", st_td_naranjas),
                        Paragraph(f"{c_pag}/{c_tot}", st_td_c),
                        Paragraph(ultimo, st_td_c),
                    ])
                    bg = BLANCO if idx % 2 == 0 else colors.HexColor("#f8fafc")
                    cmds.append(("BACKGROUND", (0, row_i), (-1, row_i), bg))
                    nro += 1
                    row_i += 1

        # Subtotal de la carrera
        rows.append([
            Paragraph("", st_th),
            Paragraph(f"  <b>SUBTOTAL CARTERA: {cname.upper()}</b>", _st("SubC", fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=NAVY)),
            Paragraph("", st_th),
            Paragraph("", st_th),
            Paragraph("", st_th),
            Paragraph(f"<b>{_fmt(carr_plan)}</b>", _st("SP", fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=NAVY, alignment=2)),
            Paragraph(f"<font color='#16a34a'><b>{_fmt(carr_pag)}</b></font>", _st("SPa", fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=VERDE, alignment=2)),
            Paragraph(f"<font color='#7c3aed'>{_fmt(carr_bec) if carr_bec > 0 else '—'}</font>", _st("SBe", fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=VIOLETA, alignment=2)),
            Paragraph(f"<font color='#dc2626'><b>Bs {_fmt(carr_saldo)}</b></font>", _st("SSa", fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=ROJO, alignment=2)),
            Paragraph(f"<b>{carr_count}</b>", _st("SCou", fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=NAVY, alignment=1)),
            Paragraph("", st_th),
        ])
        cmds.append(("BACKGROUND",  (0, row_i), (-1, row_i), colors.HexColor("#e2e8f0")))
        cmds.append(("LINEABOVE",   (0, row_i), (-1, row_i), 0.8, NAVY))
        row_i += 1

    # Fila final de Gran Total
    rows.append([
        Paragraph("<b>TOTAL INSTITUCIONAL DE DEUDA ACTIVA</b>", _st("GT1", fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=BLANCO)),
        Paragraph("", st_th),
        Paragraph("", st_th),
        Paragraph("", st_th),
        Paragraph("", st_th),
        Paragraph(f"<b>{_fmt(total_gral_plan)}</b>", _st("GTP", fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=BLANCO, alignment=2)),
        Paragraph(f"<font color='#86efac'><b>{_fmt(total_gral_pag)}</b></font>", _st("GTPag", fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=VERDE, alignment=2)),
        Paragraph(f"<font color='#d8b4fe'><b>{_fmt(total_gral_bec) if total_gral_bec > 0 else '0,00'}</b></font>", _st("GTBec", fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=VIOLETA, alignment=2)),
        Paragraph(f"<font color='#fca5a5'><b>Bs {_fmt(total_gral_saldo)}</b></font>", _st("GTSal", fontName="Helvetica-Bold", fontSize=7.5, leading=9.5, textColor=ROJO, alignment=2)),
        Paragraph(f"<b>{total_deudores}</b>", _st("GTCnt", fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=BLANCO, alignment=1)),
        Paragraph("", st_th),
    ])
    cmds.append(("BACKGROUND",  (0, row_i), (-1, row_i), NAVY))
    cmds.append(("TEXTCOLOR",   (0, row_i), (-1, row_i), BLANCO))
    cmds.append(("LINEABOVE",   (0, row_i), (-1, row_i), 1.5, NARANJA))
    cmds.append(("SPAN",        (0, row_i), (4, row_i)))
    cmds.append(("TOPPADDING",  (0, row_i), (-1, row_i), 3))
    cmds.append(("BOTTOMPADDING", (0, row_i), (-1, row_i), 3))

    # Anchos calculados exactos: 20 + 138 + 44 + 40 + 36 + 50 + 50 + 38 + 54 + 34 + 36 = 540 pt
    col_ws = [20, 138, 44, 40, 36, 50, 50, 38, 54, 34, 36]
    tbl = Table(rows, colWidths=col_ws, repeatRows=1)
    tbl.setStyle(TableStyle(cmds))
    story.append(tbl)
    story.append(Spacer(1, 6))

    # ═══════════════════════════════════════════════════════════════════════════
    # 5. NOTA LEGAL Y FIRMAS INSTITUCIONALES
    # ═══════════════════════════════════════════════════════════════════════════
    story.append(KeepTogether([
        Paragraph(
            "<b>Nota Oficial de Arqueo y Control de Morosidad:</b> El presente padrón certifica con carácter vinculante "
            "a estudiantes regulares activos que mantienen compromisos económicos pendientes al cierre de la gestión. "
            "No se computan cuotas correspondientes a estudiantes en causal de abandono o suspensión académica (congelados), "
            "cuyos derechos arancelarios fueron cerrados con resguardo de los ingresos ya percibidos.",
            st_nota,
        ),
        Spacer(1, 14),
        Table(
            [[
                Paragraph("___________________________________<br/><b>DIRECCIÓN ACADÉMICA</b><br/>Tecnológico Boliviano Alemán", st_td_c),
                Paragraph("___________________________________<br/><b>COORDINACIÓN ACADÉMICA</b><br/>Control de Estudios y Malla", st_td_c),
                Paragraph("___________________________________<br/><b>ADMINISTRACIÓN DE CAJAS</b><br/>SGETECBA Fiscalización Oficial", st_td_c),
            ]],
            colWidths=[180, 180, 180],
        ),
    ]))

    doc.build(story, canvasmaker=_NumberedCanvas)
    return buffer.getvalue()
