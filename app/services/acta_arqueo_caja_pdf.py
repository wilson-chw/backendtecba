import io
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
)

# Colores institucionales de TECBA
NAVY = colors.HexColor("#0b1a30")
NARANJA = colors.HexColor("#dc661f")
GRIS_TEXTO = colors.HexColor("#475569")
GRIS_BORDE = colors.HexColor("#cbd5e1")
GRIS_FILA = colors.HexColor("#f8fafc")
BLANCO = colors.white
NEGRO = colors.HexColor("#0f172a")
VERDE = colors.HexColor("#16a34a")
ROJO = colors.HexColor("#dc2626")

_ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
_LOGO_OFFICIAL_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaPdf.png")
_LOGO_ALT_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaOficial.png")
_LOGO_NEGRO_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoNegro.png")


def _logo_flowable(height: float = 34.0):
    for path in [_LOGO_OFFICIAL_PATH, _LOGO_ALT_PATH, _LOGO_NEGRO_PATH]:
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
    """Genera el Acta Oficial de Cierre y Arqueo de Caja en PDF."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36,
    )

    styles = getSampleStyleSheet()

    s_titulo = ParagraphStyle(
        "TituloActa",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=14,
        leading=17,
        textColor=NAVY,
        alignment=1,
    )

    s_subtitulo = ParagraphStyle(
        "SubtituloActa",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=NARANJA,
        alignment=1,
    )

    s_label = ParagraphStyle(
        "LabelInfo",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=11,
        textColor=GRIS_TEXTO,
    )

    s_val = ParagraphStyle(
        "ValorInfo",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=NEGRO,
    )

    s_header_tabla = ParagraphStyle(
        "HdrTabla",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=10,
        textColor=BLANCO,
        alignment=1,
    )

    s_celda = ParagraphStyle(
        "CeldaTabla",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=10,
        textColor=NEGRO,
    )

    s_celda_monto = ParagraphStyle(
        "CeldaMonto",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=10,
        textColor=NEGRO,
        alignment=2,
    )

    story = []

    # 1. Encabezado con Logo y Título
    logo = _logo_flowable(height=34)
    titulos_p = [
        Paragraph("INSTITUTO TECNOLÓGICO TECBA", s_subtitulo),
        Paragraph("ACTA DE CIERRE Y ARQUEO DE CAJA", s_titulo),
        Paragraph(f"Turno de Operación N° #{datos.get('id', '—')} · Gestión Contable", s_subtitulo),
    ]

    if logo:
        hdr_table = Table([[logo, titulos_p]], colWidths=[120, 420])
        hdr_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (1, 0), (1, 0), "CENTER"),
        ]))
        story.append(hdr_table)
    else:
        for p in titulos_p:
            story.append(p)

    story.append(Spacer(1, 12))

    # 2. Información del Turno y Cajero
    cajero_nombre = datos.get("cajero_nombre", "—")
    fecha_fmt = datos.get("fecha", "—")
    hora_apertura = datos.get("hora_apertura", "—")
    hora_cierre = datos.get("hora_cierre", "—")
    estado_turno = datos.get("estado", "CERRADO")
    cerrado_por = datos.get("cerrado_por_nombre", cajero_nombre)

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

    t_info = Table(info_data, colWidths=[120, 150, 120, 150])
    t_info.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), GRIS_FILA),
        ("BOX", (0, 0), (-1, -1), 1, GRIS_BORDE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(t_info)
    story.append(Spacer(1, 14))

    # 3. Cuadro Financiero de Arqueo y Conciliación
    monto_inicial = float(datos.get("monto_inicial", 0))
    total_efectivo = float(datos.get("total_efectivo", 0))
    efectivo_esperado = float(datos.get("total_efectivo_esperado", monto_inicial + total_efectivo))
    efectivo_real = float(datos.get("total_efectivo_real", 0))
    diferencia = float(datos.get("diferencia", efectivo_real - efectivo_esperado))
    total_qr = float(datos.get("total_qr", 0))
    total_transferencia = float(datos.get("total_transferencia", 0))
    total_recaudado = float(datos.get("total_recaudado", total_efectivo + total_qr + total_transferencia))
    cantidad_tx = int(datos.get("cantidad_transacciones", 0))

    if diferencia == 0:
        cuadre_texto = "<font color='#16a34a'><b>CUADRADO (0,00 Bs)</b></font>"
    elif diferencia < 0:
        cuadre_texto = f"<font color='#dc2626'><b>FALTANTE ({_money(diferencia)} Bs)</b></font>"
    else:
        cuadre_texto = f"<font color='#ea580c'><b>SOBRANTE (+{_money(diferencia)} Bs)</b></font>"

    cuadro_data = [
        [
            Paragraph("CONCEPTO FINANCIERO", s_header_tabla),
            Paragraph("DESGLOSE EN CAJA (Bs)", s_header_tabla),
            Paragraph("ESTADO / CONCILIACIÓN", s_header_tabla),
        ],
        [
            Paragraph("<b>Fondo Inicial (Caja Chica / Cambio):</b>", s_label),
            Paragraph(f"Bs {_money(monto_inicial)}", s_celda_monto),
            Paragraph("Fondo entregado al abrir", s_celda),
        ],
        [
            Paragraph("<b>+ Cobros en Efectivo del Turno:</b>", s_label),
            Paragraph(f"Bs {_money(total_efectivo)}", s_celda_monto),
            Paragraph("Efectivo recibido de alumnos", s_celda),
        ],
        [
            Paragraph("<b>= Efectivo Esperado en Caja:</b>", s_label),
            Paragraph(f"<b>Bs {_money(efectivo_esperado)}</b>", s_celda_monto),
            Paragraph("Fondo inicial + Efectivo cobrado", s_celda),
        ],
        [
            Paragraph("<b>Efectivo Físico Contado (Arqueo):</b>", s_label),
            Paragraph(f"<b>Bs {_money(efectivo_real)}</b>", s_celda_monto),
            Paragraph("Dinero físico verificado en cajón", s_celda),
        ],
        [
            Paragraph("<b>Resultado del Cuadre de Caja:</b>", s_label),
            Paragraph(cuadre_texto, s_celda_monto),
            Paragraph("Diferencia = Real - Esperado", s_celda),
        ],
        [
            Paragraph("<b>+ Ingresos por QR (Bancarizado):</b>", s_label),
            Paragraph(f"Bs {_money(total_qr)}", s_celda_monto),
            Paragraph("Depósito automático en cuenta TECBA", s_celda),
        ],
        [
            Paragraph("<b>+ Ingresos por Transferencia:</b>", s_label),
            Paragraph(f"Bs {_money(total_transferencia)}", s_celda_monto),
            Paragraph("Verificado en extracto bancario", s_celda),
        ],
        [
            Paragraph("<b>TOTAL RECAUDADO EN EL TURNO:</b>", ParagraphStyle("TotLbl", parent=s_label, fontName="Helvetica-Bold", fontSize=9, textColor=NAVY)),
            Paragraph(f"<b>Bs {_money(total_recaudado)}</b>", ParagraphStyle("TotVal", parent=s_celda_monto, fontName="Helvetica-Bold", fontSize=9, textColor=NAVY)),
            Paragraph(f"<b>{cantidad_tx} recibo(s) emitido(s)</b>", ParagraphStyle("TotTx", parent=s_celda, fontName="Helvetica-Bold", fontSize=9, textColor=NARANJA)),
        ],
    ]

    t_cuadro = Table(cuadro_data, colWidths=[220, 160, 160])
    t_cuadro.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#fed7aa")),
        ("BOX", (0, 0), (-1, -1), 1, GRIS_BORDE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(t_cuadro)
    story.append(Spacer(1, 14))

    # Observaciones si existen
    obs_ap = datos.get("observacion_apertura")
    obs_ci = datos.get("observacion_cierre")
    if obs_ap or obs_ci:
        obs_text = []
        if obs_ap:
            obs_text.append(f"<b>Apertura:</b> {obs_ap}")
        if obs_ci:
            obs_text.append(f"<b>Cierre / Arqueo:</b> {obs_ci}")
        p_obs = Paragraph(" · ".join(obs_text), s_celda)
        t_obs = Table([[Paragraph("<b>Observaciones:</b>", s_label), p_obs]], colWidths=[100, 440])
        t_obs.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fffbeb")),
            ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#fef3c7")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(t_obs)
        story.append(Spacer(1, 12))

    # 4. Detalle de Comprobantes Emitidos en el Turno (hasta 20)
    recibos = datos.get("recibos", [])
    if recibos:
        story.append(Paragraph("<b>DETALLE DE COMPROBANTES Y RECIBOS EMITIDOS EN EL TURNO</b>", ParagraphStyle("HdrSec", parent=s_label, textColor=NAVY, fontSize=8.5)))
        story.append(Spacer(1, 4))

        rec_headers = [
            Paragraph("N° RECIBO", s_header_tabla),
            Paragraph("HORA", s_header_tabla),
            Paragraph("CONCEPTO", s_header_tabla),
            Paragraph("ESTUDIANTE", s_header_tabla),
            Paragraph("MÉTODO", s_header_tabla),
            Paragraph("MONTO (Bs)", s_header_tabla),
        ]
        rec_rows = [rec_headers]

        for r in recibos[:25]:
            rec_rows.append([
                Paragraph(str(r.get("numero_recibo", "—")), s_celda),
                Paragraph(str(r.get("hora", "—")), s_celda),
                Paragraph(str(r.get("concepto", "—")), s_celda),
                Paragraph(str(r.get("estudiante_nombre", "—"))[:28], s_celda),
                Paragraph(str(r.get("metodo_pago", "—")), s_celda),
                Paragraph(f"{_money(r.get('monto', 0))}", s_celda_monto),
            ])

        t_recibos = Table(rec_rows, colWidths=[80, 50, 90, 190, 65, 65])
        t_recibos.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
            ("BOX", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#f1f5f9")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(t_recibos)
        if len(recibos) > 25:
            story.append(Paragraph(f"<i>... y {len(recibos) - 25} comprobantes adicionales registrados en el turno.</i>", ParagraphStyle("More", parent=s_celda, textColor=GRIS_TEXTO)))
        story.append(Spacer(1, 18))

    # 5. Firmas de Conformidad
    story.append(Spacer(1, 10))
    firmas_data = [
        [
            Paragraph("____________________________________________<br/><b>FIRMA DEL CAJERO RESPONSABLE</b><br/>Entregué conforme", ParagraphStyle("Firma1", parent=s_celda, alignment=1)),
            Paragraph("____________________________________________<br/><b>ADMINISTRACIÓN / CONTABILIDAD</b><br/>Recibí y audité conforme", ParagraphStyle("Firma2", parent=s_celda, alignment=1)),
        ]
    ]
    t_firmas = Table(firmas_data, colWidths=[270, 270])
    t_firmas.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    ]))
    story.append(t_firmas)

    doc.build(story)
    return buffer.getvalue()
