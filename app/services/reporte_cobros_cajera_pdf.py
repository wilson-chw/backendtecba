"""
REPORTE OFICIAL DE COBROS Y RECAUDACIÓN EN VENTANILLA — SGETECBA
================================================================
Servicio de generación de PDF para el reporte de caja individual del operador:
Permite filtrar por día, semana o rango personalizado.
Estructurado 100% en tablas limpias con montos específicos en Bolivianos (Bs).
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
AZUL         = colors.HexColor("#2563eb")
AZUL_FONDO   = colors.HexColor("#eff6ff")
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
            self.drawString(36, 16, "INSTITUTO TECNOLÓGICO SUPERIOR TECBA · REPORTE INDIVIDUAL DE COBROS DE CAJA")
            self.drawRightString(612 - 36, 16, f"Página {self._pageNumber} de {num_pages}")
            self.setStrokeColor(GRIS_BORDE)
            self.setLineWidth(0.4)
            self.line(36, 24, 612 - 36, 24)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)


def generar_reporte_cobros_cajera_pdf(datos: Dict[str, Any]) -> bytes:
    """
    Genera el Reporte Oficial de Cobros del Cajero en PDF.
    `datos` debe contener:
      - cajero: {id, nombre_completo, nombre_usuario}
      - periodo_texto: str (ej. "30/11/2026" o "Semana del 24/11 al 30/11/2026")
      - tipo_filtro: "diario" | "semanal" | "personalizado"
      - resumen: {total_recaudado, total_efectivo, total_qr, total_transferencia, cantidad_transacciones}
      - pagos: lista de cobros registrados
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=26,
        bottomMargin=32,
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
    st_td_verde = _st("TDV",  fontName="Helvetica-Bold", fontSize=6.8,  leading=8.5, textColor=VERDE, alignment=2)
    st_td_azul  = _st("TDA",  fontName="Helvetica-Bold", fontSize=6.8,  leading=8.5, textColor=AZUL, alignment=2)
    st_td_vio   = _st("TDVi", fontName="Helvetica-Bold", fontSize=6.8,  leading=8.5, textColor=VIOLETA, alignment=2)
    st_nota     = _st("Not",  fontName="Helvetica-Oblique", fontSize=6.5, leading=8.5, textColor=GRIS_TEXTO)

    story: List[Any] = []

    # ═══════════════════════════════════════════════════════════════════════════
    # 1. ENCABEZADO INSTITUCIONAL
    # ═══════════════════════════════════════════════════════════════════════════
    cajero = datos.get("cajera") or datos.get("cajero", {})
    if isinstance(cajero, dict):
        cajero_nombre = cajero.get("nombre_completo", "Operador de Cajas")
        cajero_user   = cajero.get("nombre_usuario", "cajas")
    elif isinstance(cajero, str):
        cajero_nombre = cajero
        cajero_user   = "cajas"
    else:
        cajero_nombre = "Operador de Cajas"
        cajero_user   = "cajas"

    fi = datos.get("fecha_inicio")
    ff = datos.get("fecha_fin")
    if fi and ff:
        periodo_texto = f"{fi} al {ff}" if fi != ff else fi
    else:
        periodo_texto = datos.get("periodo_texto", datetime.now().strftime("%d/%m/%Y"))

    tipo_filtro   = str(datos.get("tipo_filtro", "diario")).upper()
    now_str       = datetime.now().strftime("%d/%m/%Y %H:%M")

    logo = _logo_flowable(height=32, max_width=115)
    left_cell = [logo] if logo else [Paragraph("<b>TECBA</b>", st_titulo)]

    mid_cell = [
        Paragraph("INSTITUTO TECNOLÓGICO SUPERIOR TECBA", st_inst_top),
        Paragraph("REPORTE OFICIAL DE COBROS Y RECAUDACIÓN", st_titulo),
        Paragraph(
            f"<b>Cajero Responsable:</b> {cajero_nombre} ({cajero_user}) · <b>Rango:</b> {periodo_texto}",
            st_sub,
        ),
    ]

    meta_box = [
        Paragraph(f"<b>Emisión:</b> {now_str}", st_meta),
        Paragraph(f"<b>Modalidad:</b> {tipo_filtro}", st_meta),
        Paragraph("<b>Área:</b> Ventanilla de Cajas", st_meta),
        Paragraph("<b>Doc:</b> Fiscalización Interna", st_meta),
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
    # 2. RESUMEN DE RECAUDACIÓN POR MÉTODO DE PAGO
    # ═══════════════════════════════════════════════════════════════════════════
    pagos: List[Dict] = datos.get("pagos", [])
    resumen = datos.get("resumen", {})

    t_recaudado = float(resumen.get("total_recaudado") or resumen.get("total_cobrado") or 0)
    t_efectivo  = float(resumen.get("total_efectivo") or resumen.get("efectivo") or 0)
    t_qr        = float(resumen.get("total_qr") or resumen.get("qr") or 0)
    t_transf    = float(resumen.get("total_transferencia") or resumen.get("transferencia") or 0)
    t_otros     = float(resumen.get("total_otros") or resumen.get("otros") or 0)
    c_tx        = int(resumen.get("cantidad_transacciones") or resumen.get("cantidad_recibos") or len(pagos))

    c_efectivo  = int(resumen.get("cantidad_efectivo") or sum(1 for p in pagos if (p.get("metodo_pago") or "").upper() in ("EFECTIVO", "EFECTIVO_BS")))
    c_qr        = int(resumen.get("cantidad_qr") or sum(1 for p in pagos if (p.get("metodo_pago") or "").upper() in ("QR", "QR CODE")))
    c_transf    = int(resumen.get("cantidad_transferencia") or sum(1 for p in pagos if (p.get("metodo_pago") or "").upper() == "TRANSFERENCIA"))
    c_otros     = max(0, c_tx - c_efectivo - c_qr - c_transf)

    def _pct(v: float) -> str:
        return f"{v / t_recaudado * 100:.1f}%" if t_recaudado > 0 else "0.0%"

    story.append(Paragraph("SECCIÓN 1 — BALANCE DE RECAUDACIÓN POR CANAL DE PAGO", st_section))
    story.append(Spacer(1, 2))

    rows_res = [
        [
            Paragraph("<b>CANAL DE COBRO</b>", st_th_l),
            Paragraph("<b>N° COMPROBANTES</b>", st_th),
            Paragraph("<b>TOTAL RECAUDADO (Bs)</b>", st_th),
            Paragraph("<b>PARTICIPACIÓN</b>", st_th),
            Paragraph("<b>CONCILIACIÓN / VERIFICACIÓN</b>", st_th_l),
        ],
        [
            Paragraph("<b>Efectivo Físico (Ventanilla)</b>", st_td),
            Paragraph(f"<b>{c_efectivo}</b> recibo(s)", st_td_c),
            Paragraph(f"<b>Bs {_fmt(t_efectivo)}</b>", st_td_r),
            Paragraph(f"<b>{_pct(t_efectivo)}</b>", st_td_c),
            Paragraph("Dinero físico ingresado en gaveta de caja", st_td),
        ],
        [
            Paragraph("<b>Pagos Digitales QR (Bancarizado)</b>", st_td),
            Paragraph(f"<b>{c_qr}</b> recibo(s)", st_td_c),
            Paragraph(f"<b>Bs {_fmt(t_qr)}</b>", st_td_r),
            Paragraph(f"<b>{_pct(t_qr)}</b>", st_td_c),
            Paragraph("Depósito automático en cuenta bancaria TECBA", st_td),
        ],
        [
            Paragraph("<b>Transferencias Bancarias / Otros</b>", st_td),
            Paragraph(f"<b>{c_transf + c_otros}</b> recibo(s)", st_td_c),
            Paragraph(f"<b>Bs {_fmt(t_transf + t_otros)}</b>", st_td_r),
            Paragraph(f"<b>{_pct(t_transf + t_otros)}</b>", st_td_c),
            Paragraph("Verificado en extracto bancario institucional", st_td),
        ],
        [
            Paragraph("<b>TOTAL RECAUDADO EN EL PERÍODO</b>", _st("TRT", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO)),
            Paragraph(f"<b>{c_tx} recibos</b>", _st("TRC", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=1)),
            Paragraph(f"<b>Bs {_fmt(t_recaudado)}</b>", _st("TRR", fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=BLANCO, alignment=2)),
            Paragraph("<b>100.0%</b>", _st("TRP", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=1)),
            Paragraph(f"<b>Operaciones registradas por: {cajero_nombre}</b>", _st("TRD", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO)),
        ]
    ]

    # Anchos exactos para 540 pt: 140 + 80 + 100 + 65 + 155 = 540 pt
    tbl_res = Table(rows_res, colWidths=[140, 80, 100, 65, 155])
    tbl_res.setStyle(TableStyle([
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
    story.append(tbl_res)
    story.append(Spacer(1, 5))

    # ═══════════════════════════════════════════════════════════════════════════
    # 3. DETALLE CRONOLÓGICO DE COMPROBANTES EMITIDOS
    # ═══════════════════════════════════════════════════════════════════════════
    story.append(Paragraph("SECCIÓN 2 — DETALLE CRONOLÓGICO DE COBROS REGISTRADOS", st_section))
    story.append(Spacer(1, 2))

    pagos: List[Dict] = datos.get("pagos", [])

    rows_pagos: List[List] = [
        [
            Paragraph("<b>Nº</b>", st_th),
            Paragraph("<b>HORA / FECHA</b>", st_th),
            Paragraph("<b>Nº RECIBO</b>", st_th),
            Paragraph("<b>ESTUDIANTE</b>", st_th_l),
            Paragraph("<b>C.I.</b>", st_th),
            Paragraph("<b>CONCEPTO / CARRERA</b>", st_th_l),
            Paragraph("<b>MÉTODO</b>", st_th),
            Paragraph("<b>MONTO (Bs)</b>", st_th),
        ]
    ]

    cmds_pagos = [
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
    total_monto_pagos = 0.0

    if not pagos:
        rows_pagos.append([
            Paragraph("—", st_td_c),
            Paragraph("—", st_td_c),
            Paragraph("—", st_td_c),
            Paragraph("<i>No se registraron cobros en el período seleccionado</i>", st_td),
            Paragraph("—", st_td_c),
            Paragraph("—", st_td),
            Paragraph("—", st_td_c),
            Paragraph("0,00", st_td_r),
        ])
        cmds_pagos.append(("BACKGROUND", (0, 1), (-1, 1), BLANCO))
        row_i += 1
    else:
        for idx, p in enumerate(pagos):
            monto = float(p.get("monto", 0))
            total_monto_pagos += monto

            metodo = str(p.get("metodo_pago", "EFECTIVO")).upper()
            if metodo in ("EFECTIVO", "EFECTIVO_BS"):
                metodo_style = st_td_c
                metodo_lbl = "Efectivo"
            elif metodo == "QR":
                metodo_style = st_td_azul
                metodo_lbl = "QR"
            else:
                metodo_style = st_td_vio
                metodo_lbl = "Transf."

            hf_raw = str(p.get("hora") or p.get("creado_en") or p.get("fecha_pago") or p.get("fecha") or "—")
            if "T" in hf_raw:
                try:
                    dt = datetime.fromisoformat(hf_raw.replace("Z", "+00:00"))
                    hora_fecha = dt.strftime("%d/%m/%y %H:%M")
                except Exception:
                    hora_fecha = hf_raw[:16].replace("T", " ")
            elif len(hf_raw) == 10 and "-" in hf_raw:
                parts = hf_raw.split("-")
                hora_fecha = f"{parts[2]}/{parts[1]}/{parts[0]}" if len(parts) == 3 else hf_raw
            else:
                hora_fecha = hf_raw

            recibo = str(p.get("numero_recibo") or (f"#{p.get('id')}" if p.get('id') else "—"))
            est_nom = str(p.get("estudiante_nombre") or p.get("nombre_completo") or "—")
            est_ci  = str(p.get("estudiante_ci") or p.get("cedula_identidad") or "—")
            carr_nom = str(p.get("carrera_nombre") or "")
            conc_txt = str(p.get("concepto") or "CUOTA")
            concepto_carr = f"{conc_txt} · {carr_nom}" if carr_nom and carr_nom != "—" else conc_txt

            rows_pagos.append([
                Paragraph(str(idx + 1), st_td_c),
                Paragraph(hora_fecha, st_td_c),
                Paragraph(recibo, st_td_c),
                Paragraph(f"<b>{est_nom}</b>", st_td),
                Paragraph(est_ci, st_td_c),
                Paragraph(concepto_carr, st_td),
                Paragraph(f"<b>{metodo_lbl}</b>", metodo_style),
                Paragraph(f"<b>{_fmt(monto)}</b>", st_td_r),
            ])
            bg = BLANCO if idx % 2 == 0 else GRIS_FILA
            cmds_pagos.append(("BACKGROUND", (0, row_i), (-1, row_i), bg))
            row_i += 1

    # Fila Total de Comprobantes
    rows_pagos.append([
        Paragraph("<b>TOTAL COMPROBANTES EMITIDOS</b>", _st("TPT", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO)),
        Paragraph("", st_th),
        Paragraph("", st_th),
        Paragraph("", st_th),
        Paragraph("", st_th),
        Paragraph("", st_th),
        Paragraph(f"<b>{len(pagos)} cobros</b>", _st("TPC", fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=BLANCO, alignment=1)),
        Paragraph(f"<b>Bs {_fmt(total_monto_pagos)}</b>", _st("TPM", fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=BLANCO, alignment=2)),
    ])
    cmds_pagos.append(("BACKGROUND",  (0, row_i), (-1, row_i), NAVY))
    cmds_pagos.append(("TEXTCOLOR",   (0, row_i), (-1, row_i), BLANCO))
    cmds_pagos.append(("LINEABOVE",   (0, row_i), (-1, row_i), 1.2, NARANJA))
    cmds_pagos.append(("SPAN",        (0, row_i), (5, row_i)))
    cmds_pagos.append(("TOPPADDING",  (0, row_i), (-1, row_i), 3))
    cmds_pagos.append(("BOTTOMPADDING", (0, row_i), (-1, row_i), 3))

    # Anchos calculados exactos: 20 + 65 + 95 + 130 + 45 + 105 + 40 + 40 = 540 pt
    col_ws_pagos = [20, 65, 95, 130, 45, 105, 40, 40]
    tbl_pagos = Table(rows_pagos, colWidths=col_ws_pagos, repeatRows=1)
    tbl_pagos.setStyle(TableStyle(cmds_pagos))
    story.append(tbl_pagos)
    story.append(Spacer(1, 8))

    # ═══════════════════════════════════════════════════════════════════════════
    # 4. CERTIFICACIÓN Y FIRMAS
    # ═══════════════════════════════════════════════════════════════════════════
    story.append(KeepTogether([
        Paragraph(
            "<b>Certificación de Recaudación en Ventanilla:</b> El presente informe consolida los ingresos "
            "económicos formalmente percibidos y registrados en el Sistema SGETECBA durante el período indicado. "
            "Los montos han sido conciliados conforme a los comprobantes de cobro emitidos a los estudiantes.",
            st_nota,
        ),
        Spacer(1, 16),
        Table(
            [[
                Paragraph(f"____________________________________________<br/><b>FIRMA DEL CAJERO RESPONSABLE</b><br/>{cajero_nombre}<br/>Entregué conforme", st_td_c),
                Paragraph("____________________________________________<br/><b>ADMINISTRACIÓN / AUDITORÍA CONTABLE</b><br/>Instituto Tecnológico Superior TECBA<br/>Recibí y verifiqué conforme", st_td_c),
            ]],
            colWidths=[270, 270],
        ),
    ]))

    doc.build(story, canvasmaker=_NumberedCanvas)
    return buffer.getvalue()
