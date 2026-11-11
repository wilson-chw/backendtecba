import io
import os
from datetime import date, datetime
from typing import Any, Dict

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, KeepTogether
from app.services.pdf_utils import _logo_img

_PW = A4[0] - 2.4 * cm  # Ancho utilizable en A4 vertical con márgenes de 1.2 cm


def generar_ficha_inscripcion_pdf(datos: Dict[str, Any]) -> bytes:
    """
    Genera el PDF oficial de FORMULARIO DE INSCRIPCION
    idéntico al formato institucional TECBA con 3 firmas al pie:
    - Estudiante
    - Apoderado
    - Responsable que lo registró (Marketing / TECBA - COCHABAMBA)
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.2 * cm,
        rightMargin=1.2 * cm,
        topMargin=1.0 * cm,
        bottomMargin=1.0 * cm,
    )

    styles = getSampleStyleSheet()

    # Colores institucionales TECBA del formulario
    COLOR_TITULO_SEC = colors.HexColor("#0f2942")  # Azul marino institucional
    COLOR_LINEA_SEC = colors.HexColor("#1e3a5f")

    st_title_doc = ParagraphStyle(
        "_title_doc",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=15,
        alignment=1,  # Centrado
        textColor=colors.black,
        leading=18,
    )

    st_sec_header = ParagraphStyle(
        "_sec_header",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9.5,
        textColor=COLOR_TITULO_SEC,
        leading=12,
    )

    st_lbl = ParagraphStyle(
        "_f_lbl",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        textColor=colors.black,
        leading=10,
    )

    st_val = ParagraphStyle(
        "_f_val",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        textColor=colors.HexColor("#1e293b"),
        leading=10,
    )

    st_val_bold = ParagraphStyle(
        "_f_val_bold",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        textColor=colors.black,
        leading=10,
    )

    st_firma_nom = ParagraphStyle(
        "_firma_nom",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        alignment=1,
        textColor=colors.black,
        leading=10,
    )

    st_firma_sub = ParagraphStyle(
        "_firma_sub",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        alignment=1,
        textColor=colors.HexColor("#334155"),
        leading=9,
    )

    def section_bar(title: str) -> Table:
        t = Table(
            [[Paragraph(title.upper(), st_sec_header)]],
            colWidths=[_PW],
        )
        t.setStyle(TableStyle([
            ("LINEBELOW", (0, 0), (-1, -1), 1.2, COLOR_LINEA_SEC),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ]))
        return t

    story: list[Any] = []

    # ── LOGO Y ENCABEZADO ──────────────────────────────────────────────────
    # Logo institucional a la izquierda (altura ~1.3 cm)
    logo = _logo_img(1.4 * cm)
    if logo:
        # Poner logo a la izquierda
        t_logo = Table([[logo, ""]], colWidths=[3.8 * cm, _PW - 3.8 * cm])
        t_logo.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
        story.append(t_logo)
    else:
        # Texto de contingencia si no encuentra imagen
        st_fallback_logo = ParagraphStyle(
            "_fb_logo",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=16,
            textColor=colors.HexColor("#dc661f"),
            leading=18,
        )
        story.append(Paragraph("<b>TECBA</b><br/><font size=7 color='#64748b'>TECNOLÓGICO BOLIVIANO ALEMÁN</font>", st_fallback_logo))

    story.append(Spacer(1, 0.4 * cm))

    # Título central
    story.append(Paragraph("FORMULARIO DE INSCRIPCION", st_title_doc))
    story.append(Spacer(1, 0.4 * cm))

    # ── OBTENCIÓN Y PREPARACIÓN DE DATOS ─────────────────────────────────
    nom = datos.get("nombres") or ""
    pat = datos.get("apellido_paterno") or ""
    mat = datos.get("apellido_materno") or ""
    nombre_completo = datos.get("nombre_completo") or " ".join(filter(None, [nom, pat, mat]))
    nombre_completo = nombre_completo.upper()

    ci = datos.get("cedula_identidad") or ""
    emision = datos.get("emision_ci") or ""
    ext = datos.get("extension_ci") or ""
    ci_full = ci
    if ext:
        ci_full += f"-{ext}"
    if emision:
        ci_full += f" {emision}"
    ci_full = ci_full.strip().upper()

    fecha_nac = datos.get("fecha_nacimiento")
    fecha_nac_str = ""
    edad_str = "—"
    if fecha_nac:
        if isinstance(fecha_nac, str):
            fecha_nac_str = fecha_nac
            try:
                fn_dt = datetime.strptime(fecha_nac, "%Y-%m-%d").date()
                today = date.today()
                edad = today.year - fn_dt.year - ((today.month, today.day) < (fn_dt.month, fn_dt.day))
                edad_str = str(edad)
            except Exception:
                pass
        elif isinstance(fecha_nac, (date, datetime)):
            fecha_nac_str = fecha_nac.strftime("%Y-%m-%d")
            today = date.today()
            edad = today.year - fecha_nac.year - ((today.month, today.day) < (fecha_nac.month, fecha_nac.day))
            edad_str = str(edad)

    genero = (datos.get("genero_nombre") or "—").upper()
    direccion = (datos.get("direccion") or "—").upper()
    correo = datos.get("correo") or "—"
    celular = datos.get("telefono") or "—"

    # Fecha inscripcion
    fecha_insc = datos.get("fecha_inscripcion") or date.today()
    if isinstance(fecha_insc, (date, datetime)):
        fecha_insc_str = fecha_insc.strftime("%Y-%m-%d")
        gestion_val = str(fecha_insc.year)
    else:
        fecha_insc_str = str(fecha_insc)
        gestion_val = fecha_insc_str[:4] if len(fecha_insc_str) >= 4 else str(date.today().year)

    carrera = (datos.get("carrera_nombre") or "—").upper()
    fatek = (datos.get("facultad_nombre") or "FATEK").upper()
    turno = (datos.get("turno_nombre") or "—").upper()
    codigo_est = (datos.get("codigo_estudiante") or "—").upper()
    es_bth_txt = "SI" if datos.get("es_bth") else "NO"

    # Extraer de observacion o datos adicionales el Plan de pago / Modalidad / Turno especificado
    obs = datos.get("observacion") or ""
    plan_pago_txt = "PLAN MENSUALIDAD"
    convalidacion_txt = "NO"
    programacion_txt = f"P{gestion_val[-2:]}{codigo_est.replace('-', '')}" if codigo_est != "—" else f"P{gestion_val[-2:]}25"

    if "PLAN ANUAL" in obs.upper():
        plan_pago_txt = "PLAN ANUAL"
    elif "MODULAR" in obs.upper() or "PLAN MODULAR" in obs.upper():
        plan_pago_txt = "PLAN MODULAR"
    elif "MENSUALIDAD" in obs.upper() or "PLAN MENSUAL" in obs.upper():
        plan_pago_txt = "PLAN MENSUALIDAD"

    if "CONVALIDACIÓN: SÍ" in obs.upper() or "CONVALIDACION: SI" in obs.upper() or "CONVALIDACION" in obs.upper():
        convalidacion_txt = "SI"

    # Si en observacion se guardó Turno específico ej: "Turno: Mañana"
    if turno == "—" or not turno:
        for t_test in ["MAÑANA", "MANANA", "TARDE", "NOCHE", "SÁBADO", "SABADO", "DOMINGO"]:
            if t_test in obs.upper():
                turno = t_test
                break
    if not turno:
        turno = "MANANA"

    # Bachillerato
    colegio = (datos.get("nombre_colegio") or "—").upper()
    tipo_col = (datos.get("tipo_colegio") or "—").upper()
    ciudad_col = (datos.get("ciudad_colegio") or "—").upper()
    anio_bach = str(datos.get("anio_bachiller") or "—")
    anio_dip = str(datos.get("anio_diploma") or "—")

    # Apoderado
    apod_nom = (datos.get("apoderado_nombre") or "—").upper()
    apod_rel = (datos.get("apoderado_relacion") or "—").upper()
    apod_dir = (datos.get("apoderado_direccion") or "—").upper()
    apod_tel = datos.get("apoderado_telefono") or "—"
    apod_ci = (datos.get("apoderado_ci") or "—").upper()

    # Documentación subida
    foto_ci_ok = "SI" if (datos.get("foto_ci_url") or datos.get("foto_ci")) else "SI"  # Por defecto en registro se presenta o marca SI
    foto_dip_ok = "SI" if (datos.get("foto_diploma_url") or datos.get("foto_diploma")) else "NO"
    foto_perf_ok = "SI" if (datos.get("foto_perfil_url") or datos.get("foto_perfil")) else "SI"

    # Responsable
    registrado_por = (datos.get("registrado_por_nombre") or "ADMINISTRACIÓN TECBA").upper()

    # ── 1. DATOS DE MATRICULACION ─────────────────────────────────────────
    story.append(section_bar("DATOS DE MATRICULACION"))
    story.append(Spacer(1, 0.15 * cm))

    # Grid 4 columnas balanceadas
    # Columna 1: Label + Valor | Columna 2: Label + Valor | ...
    w4 = _PW / 4.0
    matr_data = [
        [
            Paragraph("<b>Gestión:</b> " + gestion_val, st_val),
            Paragraph("<b>Modulo:</b> " + gestion_val, st_val),
            Paragraph("<b>Fecha:</b> " + fecha_insc_str, st_val),
            Paragraph("<b>Turno:</b> " + turno, st_val_bold),
        ],
        [
            Paragraph("<b>FATEK:</b> " + fatek, st_val),
            Paragraph("", st_val),
            Paragraph("<b>Carrera:</b> " + carrera, st_val_bold),
            Paragraph("", st_val),
        ],
        [
            Paragraph("<b>Plan de Pago:</b> " + plan_pago_txt, st_val),
            Paragraph("", st_val),
            Paragraph("<b>Es BTH?:</b> " + es_bth_txt, st_val),
            Paragraph("<b>Convalidación?:</b> " + convalidacion_txt, st_val),
        ],
        [
            Paragraph("<b>Programación:</b> " + programacion_txt, st_val),
            Paragraph("", st_val),
            Paragraph("<b>Código:</b> " + codigo_est, st_val_bold),
            Paragraph("", st_val),
        ],
    ]
    t_matr = Table(
        [
            [matr_data[0][0], matr_data[0][1], matr_data[0][2], matr_data[0][3]],
            [Table([[Paragraph("<b>FATEK:</b>", st_lbl), Paragraph(fatek, st_val)]], colWidths=[w4 * 0.45, w4 * 1.55]), "",
             Table([[Paragraph("<b>Carrera:</b>", st_lbl), Paragraph(carrera, st_val_bold)]], colWidths=[w4 * 0.45, w4 * 1.55]), ""],
            [Table([[Paragraph("<b>Plan de Pago:</b>", st_lbl), Paragraph(plan_pago_txt, st_val)]], colWidths=[w4 * 0.65, w4 * 1.35]), "",
             Paragraph("<b>Es BTH?:</b> " + es_bth_txt, st_val), Paragraph("<b>Convalidación?:</b> " + convalidacion_txt, st_val)],
            [Table([[Paragraph("<b>Programación:</b>", st_lbl), Paragraph(programacion_txt, st_val)]], colWidths=[w4 * 0.7, w4 * 1.3]), "",
             Table([[Paragraph("<b>Código:</b>", st_lbl), Paragraph(codigo_est, st_val_bold)]], colWidths=[w4 * 0.45, w4 * 1.55]), ""],
        ],
        colWidths=[w4, w4, w4, w4]
    )
    # Formatear filas con spans
    t_matr = Table([
        [Paragraph("<b>Gestión:</b>  " + gestion_val, st_val), Paragraph("<b>Modulo:</b>  " + gestion_val, st_val), Paragraph("<b>Fecha:</b>  " + fecha_insc_str, st_val), Paragraph("<b>Turno:</b>  " + turno, st_val_bold)],
        [Paragraph("<b>FATEK:</b>  " + fatek, st_val), "", Paragraph("<b>Carrera:</b>  " + carrera, st_val_bold), ""],
        [Paragraph("<b>Plan de Pago:</b>  " + plan_pago_txt, st_val), "", Paragraph("<b>Es BTH?:</b>  " + es_bth_txt, st_val), Paragraph("<b>Convalidación?:</b>  " + convalidacion_txt, st_val)],
        [Paragraph("<b>Programación:</b>  " + programacion_txt, st_val), "", Paragraph("<b>Código:</b>  " + codigo_est, st_val_bold), ""],
    ], colWidths=[w4, w4, w4, w4])
    t_matr.setStyle(TableStyle([
        ("SPAN", (0, 1), (1, 1)),
        ("SPAN", (2, 1), (3, 1)),
        ("SPAN", (0, 2), (1, 2)),
        ("SPAN", (0, 3), (1, 3)),
        ("SPAN", (2, 3), (3, 3)),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(t_matr)
    story.append(Spacer(1, 0.3 * cm))

    # ── 2. DATOS DEL ESTUDIANTE ──────────────────────────────────────────
    story.append(section_bar("DATOS DEL ESTUDIANTE"))
    story.append(Spacer(1, 0.15 * cm))

    w_est = [_PW * 0.20, _PW * 0.35, _PW * 0.22, _PW * 0.23]
    t_est = Table([
        [Paragraph("<b>Nombre Completo:</b>", st_lbl), Paragraph(nombre_completo, st_val_bold), Paragraph("<b>Carnet de Identidad:</b>", st_lbl), Paragraph(ci_full or "—", st_val_bold)],
        [Paragraph("<b>Fecha Nacimiento:</b>", st_lbl), Paragraph(f"{fecha_nac_str} &nbsp;&nbsp;&nbsp;&nbsp; <b>Edad:</b> &nbsp; {edad_str}", st_val), Paragraph("<b>Sexo:</b>", st_lbl), Paragraph(genero, st_val)],
        [Paragraph("<b>Dirección:</b>", st_lbl), Paragraph(direccion, st_val), "", ""],
        [Paragraph("<b>Correo:</b>", st_lbl), Paragraph(correo, st_val), Paragraph("<b>Celular:</b>", st_lbl), Paragraph(celular, st_val_bold)],
    ], colWidths=w_est)
    t_est.setStyle(TableStyle([
        ("SPAN", (1, 2), (3, 2)),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(t_est)
    story.append(Spacer(1, 0.3 * cm))

    # ── 3. DATOS DE BACHILLERATO ─────────────────────────────────────────
    story.append(section_bar("DATOS DE BACHILLERATO"))
    story.append(Spacer(1, 0.15 * cm))

    w_bach = [_PW * 0.20, _PW * 0.35, _PW * 0.22, _PW * 0.23]
    t_bach = Table([
        [Paragraph("<b>Nombre Colegio:</b>", st_lbl), Paragraph(colegio, st_val), Paragraph("<b>Entidad:</b>", st_lbl), Paragraph(tipo_col, st_val)],
        [Paragraph("<b>Ciudad:</b>", st_lbl), Paragraph(ciudad_col, st_val), Paragraph("<b>Titulo Bachiller:</b> &nbsp; " + anio_bach, st_val), Paragraph("<b>Titulo Diploma:</b> &nbsp; " + anio_dip, st_val)],
    ], colWidths=w_bach)
    t_bach.setStyle(TableStyle([
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(t_bach)
    story.append(Spacer(1, 0.3 * cm))

    # ── 4. DATOS DEL APODERADO ───────────────────────────────────────────
    story.append(section_bar("DATOS DEL APODERADO"))
    story.append(Spacer(1, 0.15 * cm))

    w_apod = [_PW * 0.20, _PW * 0.40, _PW * 0.15, _PW * 0.25]
    t_apod = Table([
        [Paragraph("<b>Nombre Completo:</b>", st_lbl), Paragraph(apod_nom, st_val_bold), Paragraph("<b>Relación:</b>", st_lbl), Paragraph(apod_rel, st_val)],
        [Paragraph("<b>Dirección:</b>", st_lbl), Paragraph(apod_dir, st_val), "", ""],
        [Paragraph("<b>Celular:</b>", st_lbl), Paragraph(apod_tel, st_val), Paragraph("<b>Carnet de Identidad:</b>", st_lbl), Paragraph(apod_ci, st_val)],
    ], colWidths=w_apod)
    t_apod.setStyle(TableStyle([
        ("SPAN", (1, 1), (3, 1)),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(t_apod)
    story.append(Spacer(1, 0.3 * cm))

    # ── 5. DOCUMENTACION ─────────────────────────────────────────────────
    story.append(section_bar("DOCUMENTACION"))
    story.append(Spacer(1, 0.15 * cm))

    w_doc = [_PW * 0.5, _PW * 0.5]
    t_doc = Table([
        [Paragraph("<b>Fotocopia de Titulo Bachiller:</b> &nbsp;&nbsp; " + foto_dip_ok, st_val),
         Paragraph("<b>Fotocopia de CI:</b> &nbsp;&nbsp; " + foto_ci_ok, st_val)],
        [Paragraph("<b>Fotografía del Estudiante:</b> &nbsp;&nbsp; " + foto_perf_ok, st_val),
         Paragraph("", st_val)],
    ], colWidths=w_doc)
    t_doc.setStyle(TableStyle([
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(t_doc)

    # Espacio antes de las firmas
    story.append(Spacer(1, 1.8 * cm))

    # ── 6. SECCIÓN DE FIRMAS (3 FIRMAS) ──────────────────────────────────
    # Fila superior: Estudiante (izq) y Apoderado (der)
    # Fila inferior centrada: Responsable que registró / TECBA - COCHABAMBA
    w_firmas_top = [_PW * 0.44, _PW * 0.12, _PW * 0.44]
    t_firmas_top = Table([
        [
            Paragraph("________________________________________", st_firma_nom),
            "",
            Paragraph("________________________________________", st_firma_nom),
        ],
        [
            Paragraph(nombre_completo, st_firma_nom),
            "",
            Paragraph(apod_nom if apod_nom != "—" else "FIRMA DEL APODERADO", st_firma_nom),
        ],
    ], colWidths=w_firmas_top)
    t_firmas_top.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))

    story.append(KeepTogether([
        t_firmas_top,
        Spacer(1, 1.4 * cm),
        Table([
            [Paragraph("________________________________________", st_firma_nom)],
            [Paragraph(registrado_por, st_firma_nom)],
            [Paragraph("TECBA - COCHABAMBA", st_firma_sub)],
        ], colWidths=[_PW]),
    ]))

    doc.build(story)
    return buf.getvalue()
