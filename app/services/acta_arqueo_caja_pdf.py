import io
from pathlib import Path
from typing import Any, Dict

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
)

# ── Paleta institucional TECBA ────────────────────────────────────────────────
NAVY     = colors.HexColor("#0b1a30")
NARANJA  = colors.HexColor("#dc661f")
GRIS_TEXTO = colors.HexColor("#475569")
GRIS_BORDE = colors.HexColor("#cbd5e1")
GRIS_FILA  = colors.HexColor("#f8fafc")
BLANCO   = colors.white
NEGRO    = colors.HexColor("#0f172a")
VERDE    = colors.HexColor("#16a34a")
ROJO     = colors.HexColor("#dc2626")
NARANJA_CLARO = colors.HexColor("#fff7ed")

_ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
_LOGO_PATHS = [
    str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaPdf.png"),
    str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaOficial.png"),
    str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoNegro.png"),
]


def _logo_flowable(height: float = 36.0):
    for path in _LOGO_PATHS:
        if Path(path).is_file():
            try:
                img = Image(path)
                aspect = img.imageWidth / max(float(img.imageHeight), 1.0)
                img.drawHeight = height
                img.drawWidth = height * aspect
                return img
            except Exception:
                pass
    return None


def _money(value: Any) -> str:
    try:
        num = float(value or 0)
        return f"{num:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except Exception:
        return "0,00"


def generar_acta_arqueo_caja_pdf(datos: Dict[str, Any]) -> bytes:
    """Genera el Acta Oficial de Cierre y Arqueo de Caja – versión simplificada."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=40,
        rightMargin=40,
        topMargin=40,
        bottomMargin=40,
    )

    styles = getSampleStyleSheet()

    # ── Estilos ───────────────────────────────────────────────────────────────
    s_inst = ParagraphStyle(
        "Institución", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=9, leading=12,
        textColor=NARANJA, alignment=1,
    )
    s_titulo = ParagraphStyle(
        "Titulo", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=15, leading=18,
        textColor=NAVY, alignment=1,
    )
    s_subtitulo = ParagraphStyle(
        "Subtitulo", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=8.5, leading=11,
        textColor=NARANJA, alignment=1,
    )
    s_label = ParagraphStyle(
        "Label", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=8.5, leading=11,
        textColor=GRIS_TEXTO,
    )
    s_val = ParagraphStyle(
        "Valor", parent=styles["Normal"],
        fontName="Helvetica", fontSize=8.5, leading=11,
        textColor=NEGRO,
    )
    s_hdr = ParagraphStyle(
        "HdrTabla", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=8.5, leading=11,
        textColor=BLANCO, alignment=1,
    )
    s_celda = ParagraphStyle(
        "Celda", parent=styles["Normal"],
        fontName="Helvetica", fontSize=9, leading=12,
        textColor=NEGRO,
    )
    s_monto = ParagraphStyle(
        "Monto", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=9, leading=12,
        textColor=NEGRO, alignment=2,
    )
    s_nota = ParagraphStyle(
        "Nota", parent=styles["Normal"],
        fontName="Helvetica-Oblique", fontSize=7.5, leading=11,
        textColor=GRIS_TEXTO,
    )

    story = []

    # ── 1. ENCABEZADO ────────────────────────────────────────────────────────
    logo = _logo_flowable(height=36)
    titulos_p = [
        Paragraph("INSTITUTO TECNOLÓGICO TECBA", s_inst),
        Paragraph("ACTA DE CIERRE Y ARQUEO DE CAJA", s_titulo),
        Paragraph(
            f"Turno de Operación N° #{datos.get('id', '—')} · Gestión Contable",
            s_subtitulo,
        ),
    ]
    if logo:
        hdr_tbl = Table([[logo, titulos_p]], colWidths=[110, 430])
        hdr_tbl.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (1, 0), (1, 0), "CENTER"),
        ]))
        story.append(hdr_tbl)
    else:
        for p in titulos_p:
            story.append(p)

    story.append(Spacer(1, 12))

    # ── 2. DATOS DEL TURNO ───────────────────────────────────────────────────
    cajero_nombre  = datos.get("cajero_nombre", "—")
    fecha_fmt      = datos.get("fecha", "—")
    hora_apertura  = datos.get("hora_apertura", "—")
    hora_cierre    = datos.get("hora_cierre", "—")
    estado_turno   = datos.get("estado", "CERRADO")
    cerrado_por    = datos.get("cerrado_por_nombre", cajero_nombre)

    info_data = [
        [
            Paragraph("Cajero Responsable:", s_label),
            Paragraph(f"<b>{cajero_nombre}</b>", s_val),
            Paragraph("Fecha de Turno:", s_label),
            Paragraph(f"<b>{fecha_fmt}</b>", s_val),
        ],
        [
            Paragraph("Hora Apertura:", s_label),
            Paragraph(hora_apertura, s_val),
            Paragraph("Hora Cierre:", s_label),
            Paragraph(hora_cierre, s_val),
        ],
        [
            Paragraph("Estado de Caja:", s_label),
            Paragraph(f"<b>{estado_turno}</b>", s_val),
            Paragraph("Auditado / Cerrado por:", s_label),
            Paragraph(cerrado_por, s_val),
        ],
    ]
    t_info = Table(info_data, colWidths=[130, 150, 130, 130])
    t_info.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), GRIS_FILA),
        ("BOX", (0, 0), (-1, -1), 1, GRIS_BORDE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(t_info)
    story.append(Spacer(1, 16))

    # ── 3. RESUMEN DE RECAUDACIÓN POR CANAL ──────────────────────────────────
    total_efectivo      = float(datos.get("total_efectivo", 0))
    total_qr            = float(datos.get("total_qr", 0))
    total_transferencia = float(datos.get("total_transferencia", 0))
    total_recaudado     = float(datos.get("total_recaudado",
                                          total_efectivo + total_qr + total_transferencia))
    cantidad_tx         = int(datos.get("cantidad_transacciones", 0))

    # calcular participaciones
    def pct(val):
        return f"{val / total_recaudado * 100:.1f}%" if total_recaudado > 0 else "0.0%"

    s_canal_ef = ParagraphStyle("CanalEf", parent=s_celda, fontName="Helvetica-Bold")
    s_canal_qr = ParagraphStyle("CanalQr", parent=s_celda, fontName="Helvetica-Bold")
    s_canal_tr = ParagraphStyle("CanalTr", parent=s_celda, fontName="Helvetica-Bold")

    s_tot_lbl = ParagraphStyle(
        "TotLbl", parent=s_celda,
        fontName="Helvetica-Bold", fontSize=10, textColor=NAVY,
    )
    s_tot_val = ParagraphStyle(
        "TotVal", parent=s_monto,
        fontName="Helvetica-Bold", fontSize=10, textColor=NAVY,
    )
    s_pct_c = ParagraphStyle("PctC", parent=s_celda, alignment=1)
    s_tot_pct = ParagraphStyle("TotPct", parent=s_celda, fontName="Helvetica-Bold", fontSize=10, alignment=1, textColor=NAVY)

    rec_data = [
        # cabecera
        [
            Paragraph("CANAL DE COBRO", s_hdr),
            Paragraph("TOTAL RECAUDADO (Bs)", s_hdr),
            Paragraph("PARTICIPACIÓN", s_hdr),
        ],
        # efectivo
        [
            Paragraph("💵  Efectivo (Ventanilla)", s_canal_ef),
            Paragraph(f"Bs {_money(total_efectivo)}", s_monto),
            Paragraph(pct(total_efectivo), s_pct_c),
        ],
        # QR
        [
            Paragraph("📲  QR / Pago Digital", s_canal_qr),
            Paragraph(f"Bs {_money(total_qr)}", s_monto),
            Paragraph(pct(total_qr), s_pct_c),
        ],
        # transferencia / otro
        [
            Paragraph("🏦  Transferencia / Otro", s_canal_tr),
            Paragraph(f"Bs {_money(total_transferencia)}", s_monto),
            Paragraph(pct(total_transferencia), s_pct_c),
        ],
        # TOTAL
        [
            Paragraph(f"TOTAL RECAUDADO EN EL TURNO  ({cantidad_tx} recibo(s))", s_tot_lbl),
            Paragraph(f"Bs {_money(total_recaudado)}", s_tot_val),
            Paragraph("100.0%", s_tot_pct),
        ],
    ]

    t_rec = Table(rec_data, colWidths=[260, 160, 120])
    t_rec.setStyle(TableStyle([
        # cabecera
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        # filas canales – alternadas
        ("BACKGROUND", (0, 1), (-1, 1), BLANCO),
        ("BACKGROUND", (0, 2), (-1, 2), GRIS_FILA),
        ("BACKGROUND", (0, 3), (-1, 3), BLANCO),
        # fila total
        ("BACKGROUND", (0, 4), (-1, 4), NARANJA_CLARO),
        ("LINEABOVE", (0, 4), (-1, 4), 1.5, NARANJA),
        # bordes
        ("BOX", (0, 0), (-1, -1), 1, GRIS_BORDE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
        # padding
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(t_rec)
    story.append(Spacer(1, 14))

    # ── 4. RESULTADO DEL ARQUEO (cuadre de efectivo – 1 línea) ───────────────
    monto_inicial   = float(datos.get("monto_inicial", 0))
    efectivo_real   = float(datos.get("total_efectivo_real", 0))
    efectivo_esper  = monto_inicial + total_efectivo
    diferencia      = float(datos.get("diferencia", efectivo_real - efectivo_esper))

    if diferencia == 0:
        cuadre_txt  = "<font color='#16a34a'><b>CUADRADO  (0,00 Bs)</b></font>"
        cuadre_bg   = colors.HexColor("#f0fdf4")
        cuadre_borde = VERDE
    elif diferencia < 0:
        cuadre_txt  = f"<font color='#dc2626'><b>FALTANTE  ({_money(diferencia)} Bs)</b></font>"
        cuadre_bg   = colors.HexColor("#fef2f2")
        cuadre_borde = ROJO
    else:
        cuadre_txt  = f"<font color='#ea580c'><b>SOBRANTE  (+{_money(diferencia)} Bs)</b></font>"
        cuadre_bg   = colors.HexColor("#fff7ed")
        cuadre_borde = NARANJA

    s_cuadre_val = ParagraphStyle("CuadreVal", parent=s_celda, fontName="Helvetica-Bold", fontSize=9, alignment=1)

    arqueo_data = [
        [
            Paragraph("Efectivo Físico Contado (Arqueo):", s_label),
            Paragraph(f"Bs {_money(efectivo_real)}", s_monto),
            Paragraph("Resultado del Cuadre:", s_label),
            Paragraph(cuadre_txt, s_cuadre_val),
        ],
    ]
    t_arqueo = Table(arqueo_data, colWidths=[190, 110, 130, 110])
    t_arqueo.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), cuadre_bg),
        ("BOX", (0, 0), (-1, -1), 1.2, cuadre_borde),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(t_arqueo)
    story.append(Spacer(1, 14))

    # ── 5. OBSERVACIONES (opcional) ──────────────────────────────────────────
    obs_ap = datos.get("observacion_apertura")
    obs_ci = datos.get("observacion_cierre")
    if obs_ap or obs_ci:
        partes = []
        if obs_ap:
            partes.append(f"<b>Apertura:</b> {obs_ap}")
        if obs_ci:
            partes.append(f"<b>Cierre:</b> {obs_ci}")
        t_obs = Table(
            [[Paragraph("<b>Observaciones:</b>", s_label),
              Paragraph("  ·  ".join(partes), s_celda)]],
            colWidths=[100, 440],
        )
        t_obs.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fffbeb")),
            ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#fef3c7")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ]))
        story.append(t_obs)
        story.append(Spacer(1, 12))

    # ── 6. NOTA DE CERTIFICACIÓN ──────────────────────────────────────────────
    nota_p = Paragraph(
        "<b>Certificación Institucional:</b> La presente acta certifica el balance y arqueo del turno operativo de caja. "
        "El detalle nominal de pagos por estudiante y comprobantes emitidos está resguardado digitalmente "
        "en el módulo de <b>Auditoría y Registro de Cobros</b> del Sistema SGETECBA.",
        s_nota,
    )
    t_nota = Table([[nota_p]], colWidths=[540])
    t_nota.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), GRIS_FILA),
        ("BOX", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(t_nota)
    story.append(Spacer(1, 36))

    # ── 7. FIRMAS ─────────────────────────────────────────────────────────────
    s_firma = ParagraphStyle("Firma", parent=s_celda, alignment=1)
    firmas_data = [[
        Paragraph(
            "____________________________________________<br/>"
            "<b>FIRMA DEL CAJERO RESPONSABLE</b><br/>Entregué conforme",
            s_firma,
        ),
        Paragraph(
            "____________________________________________<br/>"
            "<b>ADMINISTRACIÓN / CONTABILIDAD</b><br/>Recibí y audité conforme",
            s_firma,
        ),
    ]]
    t_firmas = Table(firmas_data, colWidths=[270, 270])
    t_firmas.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    ]))
    story.append(t_firmas)

    doc.build(story)
    return buffer.getvalue()
