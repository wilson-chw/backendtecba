import io
from typing import Any, Dict, List

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, KeepTogether

from app.services.pdf_utils import (
    NARANJA,
    NARANJA_CLARO,
    NARANJA_OSCURO,
    GRIS_TEXTO,
    GRIS_BORDE_UI,
    NEGRO,
    BLANCO,
    encabezado_institucional,
    caja_resumen,
)

_PW = A4[0] - 2.4 * cm  # Ancho utilizable en A4 vertical con márgenes de 1.2 cm


def _estado_html(estado: str) -> str:
    valor = (estado or "PENDIENTE").upper()
    if valor == "CUBIERTO_BECA":
        return '<font color="#0369a1"><b>BECA</b></font>'
    color = {"PAGADO": "#047857", "PARCIAL": "#b45309"}.get(valor, "#64748b")
    return f'<font color="{color}"><b>{valor}</b></font>'


def generar_plan_pago_pdf(datos: Dict[str, Any]) -> bytes:
    """
    Genera el PDF oficial del Plan de Pagos / Kardex Económico del Estudiante
    con el membrete y logotipo institucional de TECBA.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.2 * cm,
        rightMargin=1.2 * cm,
        topMargin=1.2 * cm,
        bottomMargin=1.2 * cm,
    )

    styles = getSampleStyleSheet()

    # Estilos tipográficos
    st_sec_title = ParagraphStyle(
        "_st_sec",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        textColor=NARANJA_OSCURO,
        leading=12,
        spaceAfter=3,
    )
    st_th = ParagraphStyle(
        "_st_th",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        textColor=BLANCO,
        alignment=1,
        leading=9,
    )
    st_td = ParagraphStyle(
        "_st_td",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        textColor=NEGRO,
        leading=9,
    )
    st_td_bold = ParagraphStyle(
        "_st_td_b",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        textColor=NEGRO,
        leading=9,
    )
    st_td_center = ParagraphStyle(
        "_st_td_c",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        textColor=NEGRO,
        alignment=1,
        leading=9,
    )
    st_td_right = ParagraphStyle(
        "_st_td_r",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        textColor=NARANJA_OSCURO,
        alignment=2,
        leading=9,
    )
    st_nota = ParagraphStyle(
        "_st_nota",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=7,
        textColor=GRIS_TEXTO,
        leading=9,
    )

    story: List[Any] = []

    # 1. ENCABEZADO INSTITUCIONAL CON LOGO
    story.extend(encabezado_institucional(ancho=_PW, titulo="Kardex Económico y Plan de Pagos"))

    # 2. DATOS DEL ESTUDIANTE Y CARRERA
    est = datos.get("estudiante", {})
    plan = datos.get("plan", {})
    carrera = datos.get("carrera", {})

    tipo_plan_txt = (
        plan.get("tipo_plan_pago")
        or carrera.get("tipo_plan_pago")
        or carrera.get("regimen")
        or "Regular"
    )
    campos_resumen = [
        ("ESTUDIANTE", est.get("nombre_completo", "N/A")),
        ("CÉDULA IDENTIDAD", est.get("cedula_identidad", "S/CI")),
        ("CÓDIGO ALUMNO", est.get("codigo_estudiante", "S/C")),
        ("TELÉFONO", est.get("telefono", "-")),
        ("CARRERA", carrera.get("carrera_nombre") or "Carrera por asignar"),
        ("PLAN DE PAGO", tipo_plan_txt),
        ("MATERIAS CURSADAS", f"{plan.get('cant_materias', 0)} de {plan.get('total_pensum', 0)}"),
        ("CONDICIÓN", plan.get("condicion", "REGULAR")),
    ]
    story.extend(caja_resumen(campos_resumen, ancho=_PW))

    # 3. CARGOS INICIALES (ADMISIÓN, MATRÍCULA, PRÁCTICA Y GRADUACIÓN)
    seccion = 0
    cargos = datos.get("cargos")
    if cargos is None:
        cargos = []
        for flag_key, nombre, base_key, desc_key, neto_key in (
            ("cobrar_admision", "Costo de Admisión", "admision_base", "admision_descuento", "admision_neto"),
            ("cobrar_matricula", "Matrícula Regular", "matricula_base", "matricula_descuento", "matricula_neto"),
            ("cobrar_practica", "Práctica Empresarial", "practica_base", "practica_descuento", "practica_neto"),
            ("cobrar_graduacion", "Modalidad de Graduación", "graduacion_base", "graduacion_descuento", "graduacion_neto"),
        ):
            if plan.get(flag_key):
                cargos.append({
                    "concepto": nombre,
                    "base": plan.get(base_key, 0) or 0,
                    "descuento": plan.get(desc_key, 0) or 0,
                    "monto": plan.get(neto_key, 0) or 0,
                })

    if cargos:
        seccion += 1
        story.append(Paragraph(f"{seccion}. CARGOS INICIALES", st_sec_title))
        incluye_estados = datos.get("cargos") is not None
        if incluye_estados:
            cargos_rows = [[
                Paragraph("Concepto", st_th),
                Paragraph("Monto (Bs)", st_th),
                Paragraph("Beca (Bs)", st_th),
                Paragraph("Descuento (Bs)", st_th),
                Paragraph("A cargo (Bs)", st_th),
                Paragraph("Pagado (Bs)", st_th),
                Paragraph("Estado", st_th),
            ]]
            for c in cargos:
                monto = float(c.get("monto") or 0)
                beca = float(c.get("monto_beca") or 0)
                descuento = float(c.get("monto_descuento") or 0)
                pagado = float(c.get("monto_pagado") or 0)
                estado = c.get("estado") or ("PAGADO" if monto <= 0 else ("PARCIAL" if pagado > 0 else "PENDIENTE"))
                cargos_rows.append([
                    Paragraph(c.get("concepto") or "Cargo", st_td_bold),
                    Paragraph(f"Bs {monto:.2f}", st_td_right),
                    Paragraph(f"Bs {beca:.2f}", st_td_right),
                    Paragraph(f"Bs {descuento:.2f}", st_td_right),
                    Paragraph(f"Bs {max(0.0, monto - beca - descuento):.2f}", st_td_right),
                    Paragraph(f"Bs {pagado:.2f}", st_td_right),
                    Paragraph(_estado_html(estado), st_td_center),
                ])
            total_cargos = sum(float(c.get("monto") or 0) for c in cargos)
            total_cargos_beca = sum(float(c.get("monto_beca") or 0) for c in cargos)
            total_cargos_descuento = sum(float(c.get("monto_descuento") or 0) for c in cargos)
            total_cargos_pagado = sum(float(c.get("monto_pagado") or 0) for c in cargos)
            cargos_rows.append([
                Paragraph("SUBTOTAL INICIAL", st_td_bold),
                Paragraph(f"Bs {total_cargos:.2f}", st_td_right),
                Paragraph(f"Bs {total_cargos_beca:.2f}", st_td_right),
                Paragraph(f"Bs {total_cargos_descuento:.2f}", st_td_right),
                Paragraph(f"Bs {max(0.0, total_cargos - total_cargos_beca - total_cargos_descuento):.2f}", st_td_right),
                Paragraph(f"Bs {total_cargos_pagado:.2f}", st_td_right),
                Paragraph("", st_td),
            ])
            t_cargos = Table(cargos_rows, colWidths=[_PW * 0.27, _PW * 0.10, _PW * 0.10, _PW * 0.10, _PW * 0.14, _PW * 0.13, _PW * 0.16])
        else:
            cargos_rows = [[
                Paragraph("Concepto", st_th),
                Paragraph("Arancel Base (Bs)", st_th),
                Paragraph("Descuento (Bs)", st_th),
                Paragraph("Monto a Cobrar (Bs)", st_th),
            ]]
            for c in cargos:
                cargos_rows.append([
                    Paragraph(c.get("concepto") or "Cargo", st_td_bold),
                    Paragraph(f"Bs {float(c.get('base') or 0):.2f}", st_td_center),
                    Paragraph(f"Bs {float(c.get('descuento') or 0):.2f}", st_td_center),
                    Paragraph(f"Bs {float(c.get('monto') or 0):.2f}", st_td_right),
                ])
            cargos_rows.append([
                Paragraph("SUBTOTAL INICIAL", st_td_bold),
                Paragraph("", st_td),
                Paragraph("", st_td),
                Paragraph(f"Bs {plan.get('total_inicial', 0):.2f}", st_td_right),
            ])
            t_cargos = Table(cargos_rows, colWidths=[_PW * 0.40, _PW * 0.20, _PW * 0.20, _PW * 0.20])

        t_cargos.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NARANJA),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE_UI),
            ("BACKGROUND", (0, -1), (-1, -1), NARANJA_CLARO),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(t_cargos)
        story.append(Spacer(1, 0.25 * cm))

    # 4. MATERIAS REGISTRADAS EN ESTE PLAN
    materias = datos.get("materias", [])
    if materias:
        seccion += 1
        story.append(Paragraph(f"{seccion}. MATERIAS REGISTRADAS ({len(materias)} seleccionadas para este periodo)", st_sec_title))
        mat_rows = [
            [
                Paragraph("Nº", st_th),
                Paragraph("Código", st_th),
                Paragraph("Asignatura", st_th),
                Paragraph("Nivel / Semestre", st_th),
                Paragraph("Turno", st_th),
                Paragraph("Paralelo", st_th),
            ]
        ]
        for idx, m in enumerate(materias, start=1):
            mat_rows.append([
                Paragraph(str(idx), st_td_center),
                Paragraph(m.get("codigo", "-"), st_td_center),
                Paragraph(m.get("nombre", ""), st_td_bold),
                Paragraph(m.get("nivel", ""), st_td),
                Paragraph(m.get("turno", ""), st_td_center),
                Paragraph(m.get("paralelo", ""), st_td_center),
            ])

        t_mat = Table(mat_rows, colWidths=[_PW * 0.06, _PW * 0.14, _PW * 0.44, _PW * 0.16, _PW * 0.12, _PW * 0.08])
        t_mat.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NARANJA),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE_UI),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [BLANCO, colors.HexColor("#f8fafc")]),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(t_mat)
        story.append(Spacer(1, 0.25 * cm))

    # 5. CRONOGRAMA DE CUOTAS (FECHAS SEGÚN PERÍODO ACADÉMICO)
    cuotas = datos.get("cuotas", [])
    if cuotas:
        seccion += 1
        story.append(Paragraph(f"{seccion}. CRONOGRAMA OFICIAL DE CUOTAS ({len(cuotas)} cuotas — Fechas según período)", st_sec_title))
        cuotas_rows = [
            [
                Paragraph("Cuota", st_th),
                Paragraph("Detalle de la Cuota", st_th),
                Paragraph("Vencimiento", st_th),
                Paragraph("Monto (Bs)", st_th),
                Paragraph("Beca (Bs)", st_th),
                Paragraph("Descuento (Bs)", st_th),
                Paragraph("A cargo (Bs)", st_th),
                Paragraph("Pagado (Bs)", st_th),
                Paragraph("Estado", st_th),
            ]
        ]
        for c in cuotas:
            monto = float(c.get("monto", 0) or 0)
            beca = float(c.get("monto_beca", 0) or 0)
            descuento = float(c.get("monto_descuento", 0) or 0)
            pagado = float(c.get("monto_pagado", 0) or 0)
            saldo = c.get("saldo")
            if saldo is None:
                saldo = max(0.0, monto - beca - descuento - pagado)
            estado = c.get("estado") or ("PAGADO" if monto <= 0 else ("PARCIAL" if pagado > 0 or beca > 0 or descuento > 0 else "PENDIENTE"))
            cuotas_rows.append([
                Paragraph(f"Nº {c.get('nro')}", st_td_center),
                Paragraph(c.get("concepto", f"Cuota {c.get('nro')}"), st_td),
                Paragraph(c.get("fecha_vencimiento", ""), st_td_center),
                Paragraph(f"Bs {monto:.2f}", st_td_right),
                Paragraph(f"Bs {beca:.2f}", st_td_right),
                Paragraph(f"Bs {descuento:.2f}", st_td_right),
                Paragraph(f"Bs {max(0.0, monto - beca - descuento):.2f}", st_td_right),
                Paragraph(f"Bs {pagado:.2f}", st_td_right),
                Paragraph(_estado_html(str(estado)), st_td_center),
            ])

        t_cuotas = Table(cuotas_rows, colWidths=[
            _PW * 0.06, _PW * 0.21, _PW * 0.11, _PW * 0.10, _PW * 0.09,
            _PW * 0.09, _PW * 0.11, _PW * 0.09, _PW * 0.14,
        ])
        t_cuotas.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NARANJA),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.5, GRIS_BORDE_UI),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [BLANCO, colors.HexColor("#fffbf8")]),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(t_cuotas)
        story.append(Spacer(1, 0.25 * cm))

    # 6. RESUMEN FINANCIERO COMPACTO
    gran_total = float(plan.get("gran_total", 0) or 0)
    total_pagado = float(plan.get("total_pagado", 0) or 0)
    total_beca = float(plan.get("total_beca", 0) or 0)
    total_descuento = float(plan.get("total_descuento", 0) or 0)
    saldo = plan.get("saldo")
    if saldo is None:
        saldo = max(0.0, gran_total - total_beca - total_pagado - total_descuento)
    saldo = float(saldo)

    seccion += 1
    story.append(Paragraph(f"{seccion}. RESUMEN DEL PLAN", st_sec_title))

    if total_beca > 0 or total_descuento > 0:
        resumen_totales = [[
            Paragraph("TOTAL DEL PLAN", st_td_bold),
            Paragraph(f"Bs {gran_total:.2f}", st_td_right),
            Paragraph("BECA APLICADA", st_td_bold),
            Paragraph(f"Bs {total_beca:.2f}", st_td_right),
            Paragraph("DESCUENTO", st_td_bold),
            Paragraph(f"Bs {total_descuento:.2f}", st_td_right),
            Paragraph("SALDO A CARGO", st_td_bold),
            Paragraph(f"Bs {saldo:.2f}", st_td_right),
        ]]
        resumen_col_widths = [_PW * 0.14, _PW * 0.13, _PW * 0.13, _PW * 0.11, _PW * 0.12, _PW * 0.11, _PW * 0.14, _PW * 0.12]
    else:
        resumen_totales = [[
            Paragraph("TOTAL DEL PLAN", st_td_bold),
            Paragraph(f"Bs {gran_total:.2f}", st_td_right),
            Paragraph("SALDO A CARGO", st_td_bold),
            Paragraph(f"Bs {saldo:.2f}", st_td_right),
        ]]
        resumen_col_widths = [_PW * 0.30, _PW * 0.20, _PW * 0.30, _PW * 0.20]

    t_tot = Table(resumen_totales, colWidths=resumen_col_widths)
    t_tot.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NARANJA_CLARO),
        ("BOX", (0, 0), (-1, -1), 1.2, NARANJA),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, NARANJA),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(t_tot)

    # 7. NOTA LEGAL Y FIRMAS INSTITUCIONALES (KeepTogether)
    observacion = plan.get("observacion")
    if observacion:
        story.append(Spacer(1, 0.2 * cm))
        story.append(Paragraph(f"<b>Observación:</b> {observacion}", st_nota))
    if "ENFERMER" in str(plan.get("condicion", "")).upper():
        story.append(Spacer(1, 0.2 * cm))
        story.append(Paragraph(
            "<b>Condición Enfermería:</b> plan anual con cuota mensual fija. "
            "El monto no se calcula por materias ni por créditos.",
            st_nota,
        ))
    story.append(Spacer(1, 0.3 * cm))
    story.append(Paragraph(
        "<b>Nota:</b> El presente documento constituye el compromiso oficial de pago del estudiante. "
        "Las fechas de vencimiento se generan según el <b>período académico</b> configurado. "
        "El incumplimiento generará recargos y restricciones administrativas conforme a normativa institucional.",
        st_nota
    ))

    story.append(Spacer(1, 0.8 * cm))
    firmas = [
        [
            Paragraph("________________________________________<br/><b>Responsable de Caja / Finanzas</b><br/>Instituto Técnico TECBA", st_td_center),
            Paragraph("________________________________________<br/><b>Firma del Estudiante / Tutor</b><br/>C.I.: " + est.get("cedula_identidad", "___________"), st_td_center),
        ]
    ]
    t_firmas = Table(firmas, colWidths=[_PW * 0.5, _PW * 0.5])
    t_firmas.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(KeepTogether(t_firmas))

    doc.build(story)
    buf.seek(0)
    return buf.getvalue()
