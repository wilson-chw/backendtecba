import io
import os
from datetime import date
from typing import Any, Dict

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.services.pdf_utils import (
    BLANCO,
    GRIS_BORDE_UI,
    GRIS_TEXTO,
    NARANJA,
    NARANJA_CLARO,
    NARANJA_OSCURO,
    NEGRO,
    encabezado_institucional,
)

NAVY = colors.HexColor("#0b1a30")
VERDE = colors.HexColor("#16a34a")
ROJO = colors.HexColor("#dc2626")
AZUL = colors.HexColor("#2563eb")
NARANJA_BADGE = colors.HexColor("#ea580c")


def generar_kardex_academico_pdf(data: Dict[str, Any]) -> bytes:
    """
    Genera el PDF formal del Kardex Académico Oficial del Estudiante TECBA.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=28,
        rightMargin=28,
        topMargin=20,
        bottomMargin=20,
        title=f"Kardex Academico - {data.get('codigo_estudiante', 'TECBA')}",
        author="SGETECBA",
    )

    ancho = letter[0] - 56  # 612 - 56 = 556 pt
    styles = getSampleStyleSheet()

    st_normal = ParagraphStyle("Norm", parent=styles["Normal"], fontSize=8, leading=10, textColor=NEGRO)
    st_bold = ParagraphStyle("Bold", parent=styles["Normal"], fontSize=8, leading=10, fontName="Helvetica-Bold", textColor=NEGRO)
    st_label = ParagraphStyle("Lbl", parent=styles["Normal"], fontSize=7.5, leading=9, textColor=GRIS_TEXTO)
    st_val = ParagraphStyle("Val", parent=styles["Normal"], fontSize=8, leading=10, fontName="Helvetica-Bold", textColor=NAVY)

    story = []

    # 1. Encabezado Institucional TECBA
    story.extend(encabezado_institucional(ancho, "KARDEX ACADÉMICO OFICIAL"))
    story.append(Spacer(1, 8))

    # 2. Ficha de Datos del Estudiante
    est = data.get("estudiante", {})
    datos_est = [
        [
            Paragraph("<b>Estudiante:</b>", st_label),
            Paragraph(str(est.get("nombre_completo", "—")), st_val),
            Paragraph("<b>Cédula Identidad:</b>", st_label),
            Paragraph(f"{est.get('cedula_identidad', '—')} {est.get('emision_ci', '')}".strip(), st_val),
        ],
        [
            Paragraph("<b>Código Estudiante:</b>", st_label),
            Paragraph(str(est.get("codigo_estudiante", "—")), st_val),
            Paragraph("<b>Carrera:</b>", st_label),
            Paragraph(str(est.get("carrera_nombre", "—")), st_val),
        ],
        [
            Paragraph("<b>Facultad:</b>", st_label),
            Paragraph(str(est.get("facultad_nombre", "—")), st_val),
            Paragraph("<b>Gestión / Periodo:</b>", st_label),
            Paragraph(f"{est.get('gestion', '2026')} - {est.get('periodo_nombre', 'II Semestre')}", st_val),
        ],
        [
            Paragraph("<b>Estado Académico:</b>", st_label),
            Paragraph(str(est.get("estado_estudiante_nombre", "Regular")), st_val),
            Paragraph("<b>Fecha de Emisión:</b>", st_label),
            Paragraph(date.today().strftime("%d/%m/%Y"), st_val),
        ],
    ]

    t_est = Table(datos_est, colWidths=[ancho * 0.18, ancho * 0.35, ancho * 0.18, ancho * 0.29])
    t_est.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
        ("BOX", (0, 0), (-1, -1), 0.8, GRIS_BORDE_UI),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#f1f5f9")),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(t_est)
    story.append(Spacer(1, 8))

    # 3. Resumen de Indicadores Académicos
    res = data.get("resumen", {})
    t_res_data = [
        [
            Paragraph("<b>Materias Aprobadas</b>", ParagraphStyle("R1", alignment=1, fontSize=7.5, textColor=VERDE)),
            Paragraph("<b>Materias Reprobadas</b>", ParagraphStyle("R2", alignment=1, fontSize=7.5, textColor=ROJO)),
            Paragraph("<b>Materias Pendientes</b>", ParagraphStyle("R3", alignment=1, fontSize=7.5, textColor=NARANJA_BADGE)),
            Paragraph("<b>Materias Convalidadas</b>", ParagraphStyle("R4", alignment=1, fontSize=7.5, textColor=AZUL)),
            Paragraph("<b>Total Pensum</b>", ParagraphStyle("R5", alignment=1, fontSize=7.5, textColor=NAVY)),
        ],
        [
            Paragraph(f"<b>{res.get('aprobadas_count', 0)}</b> ({res.get('aprobadas_pct', 0)}%)", ParagraphStyle("v1", alignment=1, fontSize=9, fontName="Helvetica-Bold", textColor=VERDE)),
            Paragraph(f"<b>{res.get('reprobadas_count', 0)}</b> ({res.get('reprobadas_pct', 0)}%)", ParagraphStyle("v2", alignment=1, fontSize=9, fontName="Helvetica-Bold", textColor=ROJO)),
            Paragraph(f"<b>{res.get('pendientes_count', 0)}</b> ({res.get('pendientes_pct', 0)}%)", ParagraphStyle("v3", alignment=1, fontSize=9, fontName="Helvetica-Bold", textColor=NARANJA_BADGE)),
            Paragraph(f"<b>{res.get('convalidadas_count', 0)}</b> ({res.get('convalidadas_pct', 0)}%)", ParagraphStyle("v4", alignment=1, fontSize=9, fontName="Helvetica-Bold", textColor=AZUL)),
            Paragraph(f"<b>{res.get('total_materias', 0)}</b> materias", ParagraphStyle("v5", alignment=1, fontSize=9, fontName="Helvetica-Bold", textColor=NAVY)),
        ],
    ]
    t_res = Table(t_res_data, colWidths=[ancho * 0.2, ancho * 0.2, ancho * 0.2, ancho * 0.2, ancho * 0.2])
    t_res.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
        ("BACKGROUND", (0, 1), (-1, 1), BLANCO),
        ("BOX", (0, 0), (-1, -1), 0.6, GRIS_BORDE_UI),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, GRIS_BORDE_UI),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(t_res)
    story.append(Spacer(1, 8))

    # 4. Tabla de Materias Registradas
    materias = data.get("materias", [])
    col_w = [
        ancho * 0.05,  # N°
        ancho * 0.09,  # Gestión
        ancho * 0.16,  # Periodo
        ancho * 0.12,  # Código
        ancho * 0.33,  # Asignatura
        ancho * 0.08,  # Nivel
        ancho * 0.07,  # Nota
        ancho * 0.10,  # Estado
    ]

    th_style = ParagraphStyle("TH", fontName="Helvetica-Bold", fontSize=7.5, textColor=BLANCO, alignment=1)
    td_c = ParagraphStyle("TDC", fontName="Helvetica", fontSize=7, textColor=NEGRO, alignment=1)
    td_l = ParagraphStyle("TDL", fontName="Helvetica", fontSize=7, textColor=NEGRO)
    td_b = ParagraphStyle("TDB", fontName="Helvetica-Bold", fontSize=7.5, textColor=NEGRO, alignment=1)

    t_rows = [[
        Paragraph("N°", th_style),
        Paragraph("Gestión", th_style),
        Paragraph("Periodo", th_style),
        Paragraph("Código", th_style),
        Paragraph("Asignatura", th_style),
        Paragraph("Nivel", th_style),
        Paragraph("Nota", th_style),
        Paragraph("Estado", th_style),
    ]]

    t_custom_styles = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#e2e8f0")),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]

    for idx, m in enumerate(materias, 1):
        estado_txt = str(m.get("estado", "Pendiente"))
        nota_val = m.get("nota_final")
        nota_str = str(int(nota_val)) if (isinstance(nota_val, (int, float)) and nota_val is not None) else "—"

        color_est = NEGRO
        if estado_txt == "Aprobado":
            color_est = VERDE
        elif estado_txt == "Reprobado":
            color_est = ROJO
        elif estado_txt == "En curso":
            color_est = AZUL
        elif estado_txt == "Pendiente":
            color_est = NARANJA_BADGE
        elif estado_txt == "Convalidado":
            color_est = colors.HexColor("#7c3aed")

        td_est = ParagraphStyle(f"E_{idx}", fontName="Helvetica-Bold", fontSize=7, textColor=color_est, alignment=1)

        t_rows.append([
            Paragraph(str(idx), td_c),
            Paragraph(str(m.get("gestion", "—")), td_c),
            Paragraph(str(m.get("periodo", "—")), td_l),
            Paragraph(str(m.get("codigo", "—")), td_c),
            Paragraph(str(m.get("materia", "—")).title(), td_l),
            Paragraph(str(m.get("nivel", "—")), td_c),
            Paragraph(nota_str, td_b),
            Paragraph(estado_txt, td_est),
        ])

        if idx % 2 == 0:
            t_custom_styles.append(("BACKGROUND", (0, idx), (-1, idx), colors.HexColor("#f8fafc")))

    tabla_materias = Table(t_rows, colWidths=col_w, repeatRows=1)
    tabla_materias.setStyle(TableStyle(t_custom_styles))
    story.append(tabla_materias)

    # 5. Pie y Firmas
    story.append(Spacer(1, 20))
    st_sig = ParagraphStyle("Sig", fontName="Helvetica-Bold", fontSize=7, textColor=NAVY, alignment=1)
    st_subsig = ParagraphStyle("SubSig", fontName="Helvetica", fontSize=6, textColor=GRIS_TEXTO, alignment=1)

    firmas = Table([
        ["", ""],
        [
            Paragraph("DIRECCIÓN ACADÉMICA TECBA", st_sig),
            Paragraph("FIRMA DEL ESTUDIANTE", st_sig),
        ],
        [
            Paragraph("Sello y Validación Oficial", st_subsig),
            Paragraph("Conformidad del Historial", st_subsig),
        ],
    ], colWidths=[ancho * 0.5, ancho * 0.5], rowHeights=[1.5, 12, 10])

    firmas.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (0, 0), 0.8, NAVY),
        ("LINEABOVE", (1, 0), (1, 0), 0.8, NAVY),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 35),
        ("RIGHTPADDING", (0, 0), (-1, -1), 35),
    ]))
    story.append(firmas)

    doc.build(story)
    return buf.getvalue()
