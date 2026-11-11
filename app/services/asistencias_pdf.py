from datetime import date
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.pdf_utils import (
    NARANJA, encabezado_institucional, caja_resumen,
)

_PW = landscape(A4)[0] - 3 * cm  # usable width: 1.5 cm margins each side


def generar_pdf_asistencias(
    db: Session,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    estudiante_id: int | None = None,
    oferta_asignatura_id: int | None = None,
    estudiante_q: str | None = None,
) -> bytes:
    filters = ["da.eliminado_en IS NULL"]
    params: dict = {}

    if fecha_desde:
        filters.append("sa.fecha_clase >= :fecha_desde")
        params["fecha_desde"] = fecha_desde
    if fecha_hasta:
        filters.append("sa.fecha_clase <= :fecha_hasta")
        params["fecha_hasta"] = fecha_hasta
    if estudiante_id:
        filters.append("da.estudiante_id = :estudiante_id")
        params["estudiante_id"] = estudiante_id
    if oferta_asignatura_id:
        filters.append("sa.oferta_asignatura_id = :oferta_asignatura_id")
        params["oferta_asignatura_id"] = oferta_asignatura_id
    if estudiante_q and estudiante_q.strip():
        filters.append(
            "(LOWER(e.nombre_completo) LIKE LOWER(:estudiante_q)"
            " OR LOWER(e.cedula_identidad) LIKE LOWER(:estudiante_q))"
        )
        params["estudiante_q"] = f"%{estudiante_q.strip()}%"

    where = " AND ".join(filters)

    rows = (
        db.execute(
            text(f"""
                SELECT
                    sa.fecha_clase,
                    e.cedula_identidad,
                    e.nombre_completo,
                    asig.nombre         AS asignatura,
                    ea.nombre           AS estado_asistencia,
                    da.observacion
                FROM sgetecba.detalle_asistencia da
                JOIN sgetecba.sesiones_asistencia sa ON sa.id = da.sesion_asistencia_id
                JOIN sgetecba.estudiantes e ON e.id = da.estudiante_id
                JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
                JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
                LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
                WHERE {where}
                ORDER BY sa.fecha_clase DESC, e.nombre_completo ASC
            """),
            params,
        )
        .mappings()
        .all()
    )

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=2 * cm,
        bottomMargin=1.5 * cm,
    )

    elements = []

    elements += encabezado_institucional(_PW, "Informe de Asistencias")
    elements += caja_resumen([
        ("Desde",            str(fecha_desde) if fecha_desde else "—"),
        ("Hasta",            str(fecha_hasta) if fecha_hasta else "—"),
        ("Estudiante",       estudiante_q or "—"),
        ("Total registros",  str(len(rows))),
    ], _PW)

    header = ["Fecha", "CI", "Nombre Completo", "Asignatura", "Estado Asistencia", "Observación"]
    data = [header] + [
        [
            str(row["fecha_clase"]),
            row["cedula_identidad"] or "",
            row["nombre_completo"] or "",
            row["asignatura"] or "",
            row["estado_asistencia"] or "",
            row["observacion"] or "",
        ]
        for row in rows
    ]

    col_widths = [2.5 * cm, 2.8 * cm, 7 * cm, 7.5 * cm, 4 * cm, 4 * cm]
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle([
            ("BACKGROUND",    (0, 0), (-1, 0), NARANJA),
            ("TEXTCOLOR",     (0, 0), (-1, 0), colors.white),
            ("FONTNAME",      (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE",      (0, 0), (-1, 0), 9),
            ("FONTSIZE",      (0, 1), (-1, -1), 8),
            ("ALIGN",         (0, 0), (-1, -1), "CENTER"),
            ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
            ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.white, colors.HexColor("#eef2f7")]),
            ("GRID",          (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
            ("TOPPADDING",    (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ])
    )
    elements.append(table)

    if not rows:
        elements.append(Spacer(1, 0.5 * cm))
        styles = getSampleStyleSheet()
        elements.append(Paragraph("No se encontraron registros para los filtros aplicados.", styles["Normal"]))

    doc.build(elements)
    buffer.seek(0)
    return buffer.read()
