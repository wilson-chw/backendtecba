import io
import os
from pathlib import Path
from typing import Any, Dict
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# Colores institucionales acordes a la identidad visual de TECBA
NAVY = colors.HexColor("#0b1a30")
GRIS_TEXTO = colors.HexColor("#475569")
GRIS_BORDE = colors.HexColor("#cbd5e1")
GRIS_FILA = colors.HexColor("#f8fafc")
BLANCO = colors.white
NEGRO = colors.HexColor("#0f172a")
NARANJA = colors.HexColor("#dc661f")

# Rutas de logotipo
_ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
_LOGO_OFFICIAL_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaPdf.png")
_LOGO_ALT_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaOficial.png")
_LOGO_NEGRO_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoNegro.png")


def _logo_flowable(height: float = 30.0):
    """Carga el logo oficial a color de TECBA sobre fondo blanco."""
    path_to_use = None
    for p in [_LOGO_OFFICIAL_PATH, _LOGO_ALT_PATH, _LOGO_NEGRO_PATH]:
        if os.path.exists(p):
            path_to_use = p
            break

    if not path_to_use:
        return Paragraph("<b>TECBA</b>", ParagraphStyle("_tb", fontName="Helvetica-Bold", fontSize=12, textColor=NAVY))

    try:
        from PIL import Image as PILImage
        with PILImage.open(path_to_use) as orig:
            w_px, h_px = orig.size
            aspect = w_px / h_px if h_px else 3.8
        return Image(path_to_use, width=height * aspect, height=height)
    except Exception:
        return Paragraph("<b>TECBA</b>", ParagraphStyle("_tb", fontName="Helvetica-Bold", fontSize=12, textColor=NAVY))


def _money(value: Any) -> str:
    try:
        return f"{float(value or 0):.2f}"
    except Exception:
        return "0.00"


def _fmt(value: Any) -> str:
    return f"Bs {_money(value)}"


def _crear_bloque_comprobante(datos: Dict[str, Any], tipo_copia: str, ancho: float, num_pagos: int) -> list:
    """Genera medio pliego idéntico de Comprobante de Pago (Copia Personal / Copia Estudiante)."""
    styles = getSampleStyleSheet()

    compact = num_pagos >= 5
    fs_th = 6.0 if compact else 6.5
    fs_td = 6.0 if compact else 6.5
    pad_v = 1.5 if compact else 2.2
    espacio_firmas = 38 if compact else 48

    st_title = ParagraphStyle(
        f"_cp_title_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=12, leading=14, alignment=1, textColor=NAVY,
    )
    st_sub = ParagraphStyle(
        f"_cp_sub_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=6.5, leading=8, textColor=GRIS_TEXTO,
    )
    st_lbl = ParagraphStyle(
        f"_cp_lbl_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=6.8, leading=8.5, textColor=NAVY,
    )
    st_val = ParagraphStyle(
        f"_cp_val_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica",
        fontSize=6.8, leading=8.5, textColor=NEGRO,
    )
    st_th = ParagraphStyle(
        f"_cp_th_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=fs_th, leading=fs_th + 1.5, textColor=BLANCO, alignment=1,
    )
    st_th_l = ParagraphStyle(
        f"_cp_th_l_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=fs_th, leading=fs_th + 1.5, textColor=BLANCO, alignment=0,
    )
    st_th_r = ParagraphStyle(
        f"_cp_th_r_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=fs_th, leading=fs_th + 1.5, textColor=BLANCO, alignment=2,
    )
    st_td = ParagraphStyle(
        f"_cp_td_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica",
        fontSize=fs_td, leading=fs_td + 1.5, textColor=NEGRO, alignment=1,
    )
    st_td_l = ParagraphStyle(
        f"_cp_td_l_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica",
        fontSize=fs_td, leading=fs_td + 1.5, textColor=NEGRO, alignment=0,
    )
    st_td_b = ParagraphStyle(
        f"_cp_td_b_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=fs_td, leading=fs_td + 1.5, textColor=NEGRO, alignment=0,
    )
    st_td_r = ParagraphStyle(
        f"_cp_td_r_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=fs_td, leading=fs_td + 1.5, textColor=NEGRO, alignment=2,
    )
    st_sig = ParagraphStyle(
        f"_cp_sig_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=7, leading=8.5, textColor=NAVY, alignment=1,
    )
    st_sig_sub = ParagraphStyle(
        f"_cp_sig_sub_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica",
        fontSize=6, leading=7.5, textColor=GRIS_TEXTO, alignment=1,
    )

    flowables = []

    # 1. Cabecera con Logo y Título
    logo = _logo_flowable(30.0)
    col_l = 120.0
    col_c = ancho - 120.0
    header_table = Table(
        [[logo, Paragraph("COMPROBANTE DE PAGO", st_title)]],
        colWidths=[col_l, col_c],
    )
    header_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, 0), "LEFT"),
        ("ALIGN", (1, 0), (1, 0), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    flowables.append(header_table)

    # 2. Subtítulo tipo de copia
    flowables.append(Paragraph(tipo_copia.upper(), st_sub))
    flowables.append(Spacer(1, 1.5))

    # Línea horizontal superior
    line1 = Table([[""]], colWidths=[ancho], rowHeights=[1.2])
    line1.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NAVY),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    flowables.append(line1)
    flowables.append(Spacer(1, 2))

    # 3. Datos del Estudiante y del Pago
    est = datos.get("estudiante", {})
    car = datos.get("carrera", {})
    plan = datos.get("plan", {})

    ci = str(est.get("cedula_identidad") or "").strip()
    ext = str(est.get("emision_ci") or est.get("extension_ci") or "").strip()
    ci_texto = f"{ci} {ext}".strip() if ext else ci

    comprobante_nro = str(datos.get("grupo_comprobante") or "—")
    fecha_hora = f"{datos.get('fecha_pago') or '—'} {datos.get('hora_pago') or ''}".strip()
    metodo_pago = str(datos.get("metodo_pago") or "EFECTIVO").upper()
    cajero = str(datos.get("registrado_por") or "Operador de Cajas").strip()

    info_data = [
        [
            Paragraph("<b>ESTUDIANTE:</b>", st_lbl),
            Paragraph(str(est.get("nombre_completo") or "—").upper(), st_val),
            Paragraph("<b>Nº COMPROBANTE:</b>", st_lbl),
            Paragraph(comprobante_nro, st_val),
        ],
        [
            Paragraph("<b>CARNET / C.I.:</b>", st_lbl),
            Paragraph(ci_texto or "—", st_val),
            Paragraph("<b>FECHA Y HORA:</b>", st_lbl),
            Paragraph(fecha_hora, st_val),
        ],
        [
            Paragraph("<b>CARRERA:</b>", st_lbl),
            Paragraph(str(car.get("nombre") or "—").upper(), st_val),
            Paragraph("<b>MÉTODO DE PAGO:</b>", st_lbl),
            Paragraph(metodo_pago, st_val),
        ],
    ]
    col_w_info = [75, ancho - 75 - 105 - 85, 105, 85]
    info_table = Table(info_data, colWidths=col_w_info)
    info_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 1.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2),
    ]))
    flowables.append(info_table)
    flowables.append(Spacer(1, 2))

    # Línea horizontal separadora
    line2 = Table([[""]], colWidths=[ancho], rowHeights=[1.0])
    line2.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NAVY),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    flowables.append(line2)
    flowables.append(Spacer(1, 3))

    # 4. Tabla de Conceptos Pagados
    # Columnas: N | DESCRIPCIÓN / CONCEPTO | TIPO | N° RECIBO | MONTO (Bs)
    col_w_pagos = [18, ancho - 18 - 85 - 95 - 65, 85, 95, 65]
    t_rows = [[
        Paragraph("N", st_th),
        Paragraph("CONCEPTO / DETALLE", st_th_l),
        Paragraph("TIPO", st_th),
        Paragraph("Nº RECIBO", st_th),
        Paragraph("MONTO (Bs)", st_th_r),
    ]]

    pagos = datos.get("pagos", [])
    total_monto = 0.0
    for idx, p in enumerate(pagos, start=1):
        monto_val = float(p.get("monto") or 0)
        total_monto += monto_val
        t_rows.append([
            Paragraph(str(idx), st_td),
            Paragraph(str(p.get("descripcion") or "Pago").upper(), st_td_b),
            Paragraph(str(p.get("tipo") or p.get("concepto") or "CUOTA").upper(), st_td),
            Paragraph(str(p.get("numero_recibo") or "—"), st_td),
            Paragraph(_money(monto_val), st_td_r),
        ])

    # Fila de Total
    t_rows.append([
        Paragraph("", st_td),
        Paragraph("<b>TOTAL PAGADO:</b>", st_td_b),
        Paragraph("", st_td),
        Paragraph("", st_td),
        Paragraph(f"<b>{_fmt(total_monto)}</b>", st_td_r),
    ])

    table_pagos = Table(t_rows, colWidths=col_w_pagos, repeatRows=1)
    t_style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), BLANCO),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.3, GRIS_BORDE),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
        ("TOPPADDING", (0, 0), (-1, -1), pad_v),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
        # Estilo para la fila de total
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f1f5f9")),
        ("LINEABOVE", (0, -1), (-1, -1), 1.0, NAVY),
    ]
    for r_idx in range(1, len(t_rows) - 1):
        if r_idx % 2 == 0:
            t_style.append(("BACKGROUND", (0, r_idx), (-1, r_idx), GRIS_FILA))
    table_pagos.setStyle(TableStyle(t_style))
    flowables.append(table_pagos)

    # Resumen breve de saldo si existe plan
    total_descuento = sum(float(p.get("descuento_aplicado") or 0) for p in pagos)
    if total_descuento > 0:
        flowables.append(Spacer(1, 2))
        flowables.append(
            Paragraph(
                f"<b>Descuento autorizado:</b> {_fmt(total_descuento)} &nbsp;&nbsp;|&nbsp;&nbsp; "
                f"<b>Total del plan:</b> {_fmt(float(plan.get('total_plan') or 0))}",
                st_sub,
            )
        )

    descuento_info = datos.get("descuento_info")
    if descuento_info:
        flowables.append(Spacer(1, 3))
        flowables.append(Paragraph("<b>INFORMACIÓN DEL DESCUENTO APLICADO</b>", st_sub))
        resumen_descuento = (
            f"<b>Porcentaje:</b> {float(descuento_info.get('porcentaje') or 0):.2f}% &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Subtotal:</b> {_fmt(descuento_info.get('subtotal'))} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Descuento:</b> {_fmt(descuento_info.get('monto_descuento'))} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Pagado:</b> {_fmt(descuento_info.get('total_pagado'))}"
        )
        flowables.append(Paragraph(resumen_descuento, st_sub))

        motivo = str(descuento_info.get("motivo") or "").strip()
        if motivo:
            flowables.append(Paragraph(f"<b>Motivo / observación:</b> {escape(motivo)}", st_sub))

        documento_url = str(descuento_info.get("documento_url") or "").strip()
        if documento_url:
            nombre_documento = os.path.basename(documento_url.split("?", 1)[0]) or "Documento de autorización"
            url_segura = escape(documento_url, {'"': "&quot;"})
            flowables.append(
                Paragraph(
                    f'<b>Documento de autorización:</b> '
                    f'<link href="{url_segura}" color="#1d4ed8">{escape(nombre_documento)}</link>',
                    st_sub,
                )
            )
        else:
            flowables.append(Paragraph("<b>Documento de autorización:</b> No se adjuntó documento.", st_sub))

        aplicado_por = str(descuento_info.get("aplicado_por") or "").strip()
        fecha_descuento = str(descuento_info.get("fecha") or "").strip()
        if aplicado_por or fecha_descuento:
            flowables.append(
                Paragraph(
                    f"<b>Aplicado por:</b> {escape(aplicado_por or 'Caja TECBA')} &nbsp;&nbsp;|&nbsp;&nbsp; "
                    f"<b>Fecha:</b> {escape(fecha_descuento or '-')}",
                    st_sub,
                )
            )

    saldo = plan.get("saldo")
    if saldo is not None:
        flowables.append(Spacer(1, 2))
        saldo_p = Paragraph(
            f"<b>Saldo restante del plan:</b> {_fmt(saldo)} &nbsp;&nbsp;|&nbsp;&nbsp; <b>Estado del Plan:</b> {plan.get('estado', 'ACTIVO')}",
            st_sub,
        )
        flowables.append(saldo_p)

    # 5. Firmas (Estudiante y Cajero / Responsable)
    flowables.append(Spacer(1, espacio_firmas))

    ancho_firma = ancho * 0.36
    padding_firma = (ancho * 0.5 - ancho_firma) / 2

    # Si hay cajero especificado, mostrarlo debajo de la firma
    cajero_label = f"<b>REGISTRADO POR:</b> {cajero.upper()}" if cajero else "<b>RESPONSABLE DE CAJA</b>"

    firmas = Table(
        [
            ["", ""],
            [
                Paragraph("FIRMA DEL ESTUDIANTE", st_sig),
                Paragraph("CAJAS / COBRANZAS", st_sig),
            ],
            [
                Paragraph("RECIBÍ CONFORME", st_sig_sub),
                Paragraph(cajero_label, st_sig_sub),
            ],
        ],
        colWidths=[ancho * 0.5, ancho * 0.5],
        rowHeights=[1.5, 11, 10],
    )
    firmas.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (0, 0), 0.8, NEGRO),
        ("LINEABOVE", (1, 0), (1, 0), 0.8, NEGRO),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("LEFTPADDING", (0, 0), (0, -1), padding_firma),
        ("RIGHTPADDING", (0, 0), (0, -1), padding_firma),
        ("LEFTPADDING", (1, 0), (1, -1), padding_firma),
        ("RIGHTPADDING", (1, 0), (1, -1), padding_firma),
        ("TOPPADDING", (0, 0), (-1, 0), 0),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 0),
        ("TOPPADDING", (0, 1), (-1, 1), 3),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 1),
        ("TOPPADDING", (0, 2), (-1, 2), 0),
        ("BOTTOMPADDING", (0, 2), (-1, 2), 0),
    ]))
    flowables.append(firmas)

    return flowables


def _resolver_documento_local(documento_url: str) -> Path | None:
    """Devuelve la ruta local del documento de autorización si está almacenado en uploads."""
    url = (documento_url or "").strip()
    if not url:
        return None
    ruta = url.split("?", 1)[0].replace("\\", "/")
    if "uploads/" in ruta:
        rel = "uploads/" + ruta.split("uploads/", 1)[1]
    elif ruta.startswith("/"):
        rel = ruta.lstrip("/")
    else:
        return None
    candidatos = [
        Path.cwd() / rel,
        Path.cwd() / "backend" / rel,
        _ROOT_DIR / rel,
        _ROOT_DIR / "backend" / rel,
    ]
    for candidato in candidatos:
        try:
            if candidato.is_file():
                return candidato
        except OSError:
            continue
    return None


def generar_comprobante_pago_pdf(datos: Dict[str, Any]) -> bytes:
    """
    Genera el COMPROBANTE DE PAGO oficial en formato Letter/A4,
    duplicado 2 veces en la misma página:
      - COPIA PERSONAL COCHABAMBA (institución / cajas)
      - COPIA ESTUDIANTE
    con línea guía punteada de corte en el medio.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=26,
        rightMargin=26,
        topMargin=16,
        bottomMargin=16,
        title=f"Comprobante de Pago - {datos.get('grupo_comprobante', '')}",
        author="SGETECBA - Cajas",
    )
    ancho = letter[0] - 52  # 560 pt

    pagos = datos.get("pagos", [])
    num_pagos = len(pagos)

    story = []
    # Copia 1: Personal / Institucional
    story.extend(_crear_bloque_comprobante(datos, "COPIA PERSONAL COCHABAMBA", ancho, num_pagos))

    # Línea de corte punteada con tijera
    cut_pad = 6 if num_pagos >= 5 else 10
    story.append(Spacer(1, cut_pad))
    st_cut = ParagraphStyle(
        "_cut_cp", fontName="Helvetica", fontSize=6.5,
        textColor=colors.HexColor("#94a3b8"), alignment=1, leading=8,
    )
    story.append(Paragraph(
        "✂ - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - ✂",
        st_cut,
    ))
    story.append(Spacer(1, cut_pad))

    # Copia 2: Estudiante
    story.extend(_crear_bloque_comprobante(datos, "COPIA ESTUDIANTE", ancho, num_pagos))

    # Página adicional con la carta / autorización del descuento (si es una imagen local).
    descuento_info = datos.get("descuento_info")
    if descuento_info:
        documento_url = str(descuento_info.get("documento_url") or "").strip()
        documento_local = _resolver_documento_local(documento_url)
        if documento_local and documento_local.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            try:
                from PIL import Image as PILImage

                with PILImage.open(documento_local) as imagen:
                    w_px, h_px = imagen.size
                max_ancho = ancho
                max_alto = 590
                aspect = (w_px / h_px) if h_px else 1.0
                ancho_img = max_ancho
                alto_img = ancho_img / aspect if aspect else max_alto
                if alto_img > max_alto:
                    alto_img = max_alto
                    ancho_img = alto_img * aspect

                styles = getSampleStyleSheet()
                st_doc_titulo = ParagraphStyle(
                    "_doc_auth_titulo",
                    parent=styles["Normal"],
                    fontName="Helvetica-Bold",
                    fontSize=12,
                    leading=14,
                    alignment=1,
                    textColor=NAVY,
                )
                st_doc_sub = ParagraphStyle(
                    "_doc_auth_sub",
                    parent=styles["Normal"],
                    fontName="Helvetica",
                    fontSize=7.5,
                    leading=9.5,
                    alignment=1,
                    textColor=GRIS_TEXTO,
                )
                story.append(PageBreak())
                story.append(Paragraph("DOCUMENTO DE AUTORIZACIÓN DEL DESCUENTO", st_doc_titulo))
                story.append(Spacer(1, 4))
                story.append(Paragraph(
                    f"Comprobante: {escape(str(datos.get('grupo_comprobante') or '-'))} "
                    f"&nbsp;&nbsp;|&nbsp;&nbsp; Descuento: {escape(_fmt(descuento_info.get('monto_descuento')))} "
                    f"&nbsp;&nbsp;|&nbsp;&nbsp; Motivo: {escape(str(descuento_info.get('motivo') or '-'))}",
                    st_doc_sub,
                ))
                story.append(Spacer(1, 12))
                story.append(Image(str(documento_local), width=ancho_img, height=alto_img))
            except Exception:
                pass

    doc.build(story)
    return buf.getvalue()


def generar_reporte_pagos_pdf(datos: Dict[str, Any]) -> bytes:
    """Reporte consolidado del historial de pagos (para consulta de múltiples pagos)."""
    # Mantiene formato estándar completo para historial
    from app.services.pdf_utils import encabezado_institucional, caja_resumen
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm

    pw = A4[0] - 2.4 * cm
    styles = getSampleStyleSheet()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.2 * cm,
        rightMargin=1.2 * cm,
        topMargin=1.2 * cm,
        bottomMargin=1.2 * cm,
        title="Historial de Pagos",
        author="SGETECBA",
    )
    story = []
    story.extend(encabezado_institucional(ancho=pw, titulo="Historial de Pagos"))

    est = datos.get("estudiante", {})
    car = datos.get("carrera", {})
    per = datos.get("periodo", {})
    plan = datos.get("plan", {})
    campos = [
        ("ESTUDIANTE", est.get("nombre_completo") or "N/A"),
        ("CÉDULA IDENTIDAD", est.get("cedula_identidad") or "S/CI"),
        ("CÓDIGO ALUMNO", est.get("codigo_estudiante") or "S/C"),
        ("TELÉFONO", est.get("telefono") or "-"),
        ("CARRERA", car.get("nombre") or "Carrera por asignar"),
        ("PERÍODO", per.get("nombre") or "Sin período"),
        ("PLAN DE PAGOS", f"Nº {plan.get('id')}" if plan.get("id") else "-"),
        ("ESTADO DEL PLAN", plan.get("estado") or "PENDIENTE"),
    ]
    story.extend(caja_resumen(campos, ancho=pw))
    story.append(Spacer(1, 0.4 * cm))

    st_th = ParagraphStyle("_r_th", fontName="Helvetica-Bold", fontSize=8, textColor=BLANCO, alignment=1)
    st_td = ParagraphStyle("_r_td", fontName="Helvetica", fontSize=7.5, textColor=NEGRO)
    st_td_r = ParagraphStyle("_r_tdr", fontName="Helvetica-Bold", fontSize=7.5, textColor=NAVY, alignment=2)

    rows = [[Paragraph(h, st_th) for h in ["Concepto", "Tipo", "Fecha", "Nº Recibo", "Método", "Monto (Bs)", "Descuento (Bs)"]]]
    total = 0.0
    total_descuento = 0.0
    for p in datos.get("pagos", []):
        m = float(p.get("monto") or 0)
        d = float(p.get("descuento_aplicado") or 0)
        total += m
        total_descuento += d
        rows.append([
            Paragraph(p.get("descripcion") or "Pago", st_td),
            Paragraph(p.get("tipo") or p.get("concepto") or "-", st_td),
            Paragraph(p.get("fecha") or "-", st_td),
            Paragraph(p.get("numero_recibo") or "-", st_td),
            Paragraph(p.get("metodo_pago") or "-", st_td),
            Paragraph(_money(m), st_td_r),
            Paragraph(_money(d) if d > 0 else "—", st_td_r),
        ])
    rows.append([
        Paragraph("<b>TOTAL</b>", st_td),
        Paragraph("", st_td),
        Paragraph("", st_td),
        Paragraph("", st_td),
        Paragraph("", st_td),
        Paragraph(f"<b>{_fmt(total)}</b>", st_td_r),
        Paragraph(f"<b>{_fmt(total_descuento)}</b>", st_td_r),
    ])

    col_w = [pw * 0.26, pw * 0.10, pw * 0.11, pw * 0.19, pw * 0.09, pw * 0.13, pw * 0.12]
    t = Table(rows, colWidths=col_w)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f1f5f9")),
        ("LINEABOVE", (0, -1), (-1, -1), 1.0, NAVY),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(t)

    doc.build(story)
    return buf.getvalue()
