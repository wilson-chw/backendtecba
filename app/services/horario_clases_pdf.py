import io
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
from datetime import time, date

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy.orm import Session
from sqlalchemy import text

# Paleta pastel armónica para las materias en la cuadrícula
PALETA_MATERIAS = [
    {"bg": colors.HexColor("#c7d2fe"), "text": colors.HexColor("#1e3a8a"), "borde": colors.HexColor("#818cf8")},  # Azul suave
    {"bg": colors.HexColor("#fed7aa"), "text": colors.HexColor("#9a3412"), "borde": colors.HexColor("#fb923c")},  # Melocotón / Naranja
    {"bg": colors.HexColor("#fef08a"), "text": colors.HexColor("#854d0e"), "borde": colors.HexColor("#facc15")},  # Amarillo suave
    {"bg": colors.HexColor("#bbf7d0"), "text": colors.HexColor("#14532d"), "borde": colors.HexColor("#4ade80")},  # Verde menta
    {"bg": colors.HexColor("#e9d5ff"), "text": colors.HexColor("#581c87"), "borde": colors.HexColor("#c084fc")},  # Lavanda / Púrpura
    {"bg": colors.HexColor("#e2e8f0"), "text": colors.HexColor("#1e293b"), "borde": colors.HexColor("#94a3b8")},  # Gris pizarra
    {"bg": colors.HexColor("#fbcfe8"), "text": colors.HexColor("#831843"), "borde": colors.HexColor("#f472b6")},  # Rosa suave
    {"bg": colors.HexColor("#99f6e4"), "text": colors.HexColor("#134e4a"), "borde": colors.HexColor("#2dd4bf")},  # Turquesa
    {"bg": colors.HexColor("#fed7d7"), "text": colors.HexColor("#742a2a"), "borde": colors.HexColor("#feb2b2")},  # Salmón
    {"bg": colors.HexColor("#e2e8f0"), "text": colors.HexColor("#0f172a"), "borde": colors.HexColor("#cbd5e1")},  # Ceniza
]

_ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
_LOGO_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoNegro.png")


def _logo_flowable():
    if os.path.exists(_LOGO_PATH):
        try:
            return Image(_LOGO_PATH, width=95, height=24)
        except Exception:
            pass
    return Paragraph(
        "<b>TECBA</b>",
        ParagraphStyle("_logo_fb", fontName="Helvetica-Bold", fontSize=14, textColor=colors.HexColor("#0b1a30"))
    )


def generar_pdf_horario_clases(
    db: Session,
    periodo_id: int,
    carrera_id: int,
    nivel_id: Optional[int] = None,
    turno_id: Optional[int] = None,
    grupo_id: Optional[int] = None,
) -> Optional[bytes]:
    """
    Genera el reporte oficial de HORARIO DE CLASES en formato apaisado (Landscape),
    con la matriz visual semanal por colores y la relación de asignaturas, docentes y horas.
    """
    # Consulta de datos planificados
    filtro_nivel = "AND oa.nivel_academico_id = :nivel_id" if nivel_id else ""
    filtro_turno = "AND oa.turno_id = :turno_id" if turno_id else ""
    filtro_grupo = "AND oa.grupo_id = :grupo_id" if grupo_id else ""

    params = {
        "periodo_id": periodo_id,
        "carrera_id": carrera_id,
    }
    if nivel_id:
        params["nivel_id"] = nivel_id
    if turno_id:
        params["turno_id"] = turno_id
    if grupo_id:
        params["grupo_id"] = grupo_id

    sql = f"""
        SELECT oa.id as oferta_id, pa.nombre as periodo,
               c.nombre as carrera, c.codigo as carrera_codigo,
               na.id as nivel_id, na.nombre as nivel,
               t.id as turno_id, t.nombre as turno,
               g.id as grupo_id, g.nombre as grupo,
               a.id as asignatura_id, a.codigo as asig_codigo, a.nombre as asignatura,
               COALESCE(p.horas, a.horas_semanales, 6) as total_horas,
               d.id as docente_id, d.nombres || ' ' || d.apellidos as docente,
               hc.id as horario_id, hc.dia_semana,
               to_char(hc.hora_inicio, 'HH24:MI') as hora_inicio,
               to_char(hc.hora_fin, 'HH24:MI') as hora_fin
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
        LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
        LEFT JOIN sgetecba.asignaciones_docente ad ON ad.oferta_asignatura_id = oa.id AND ad.activo = TRUE AND ad.eliminado_en IS NULL
        LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
        LEFT JOIN sgetecba.horario_clases hc ON hc.oferta_asignatura_id = oa.id AND hc.activo = TRUE AND hc.eliminado_en IS NULL
        LEFT JOIN sgetecba.pensum p ON p.carrera_id = oa.carrera_id AND p.asignatura_id = oa.asignatura_id AND p.eliminado_en IS NULL
        WHERE oa.carrera_id = :carrera_id
          AND oa.periodo_academico_id = :periodo_id
          AND oa.eliminado_en IS NULL
          AND (oa.turno_id IS NOT NULL OR oa.grupo_id IS NOT NULL)
          {filtro_nivel}
          {filtro_turno}
          {filtro_grupo}
        ORDER BY na.id, a.nombre, hc.dia_semana, hc.hora_inicio
    """

    rows = db.execute(text(sql), params).mappings().all()
    if not rows:
        return None

    # Mapeo de materias y asignación de colores
    materias_map = {}
    color_idx = 0
    for r in rows:
        aid = r["asignatura_id"]
        if aid not in materias_map:
            c = PALETA_MATERIAS[color_idx % len(PALETA_MATERIAS)]
            color_idx += 1
            materias_map[aid] = {
                "id": aid,
                "codigo": r["asig_codigo"],
                "nombre": r["asignatura"],
                "docente": (r["docente"] or "POR ASIGNAR").strip(),
                "horas": int(r["total_horas"] or 6),
                "color": c,
                "horarios": []
            }
        if r["horario_id"] and r["dia_semana"] and r["hora_inicio"]:
            materias_map[aid]["horarios"].append({
                "dia": r["dia_semana"],
                "inicio": r["hora_inicio"],
                "fin": r["hora_fin"],
                "docente": (r["docente"] or "POR ASIGNAR").strip()
            })

    # Extraer todos los intervalos de tiempo
    slots_set = set()
    for m in materias_map.values():
        for h in m["horarios"]:
            slots_set.add((h["inicio"], h["fin"]))

    sorted_slots = sorted(list(slots_set), key=lambda x: x[0])

    # Interpolar recreo/descanso si hay hueco en la mañana
    slots_con_descanso = []
    for i, slot in enumerate(sorted_slots):
        if i > 0:
            prev_fin = sorted_slots[i-1][1]
            curr_ini = slot[0]
            if prev_fin < curr_ini and curr_ini <= "14:00":
                slots_con_descanso.append((prev_fin, curr_ini, True))
        slots_con_descanso.append((slot[0], slot[1], False))

    # Parámetros del documento
    buf = io.BytesIO()
    PAGE_WIDTH, PAGE_HEIGHT = landscape(letter)
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(letter),
        leftMargin=24,
        rightMargin=24,
        topMargin=18,
        bottomMargin=18,
        title="Horario de Clases - TECBA",
        author="SGETECBA",
    )
    USABLE_WIDTH = PAGE_WIDTH - 48

    first_row = rows[0]
    carrera_nombre = first_row["carrera"]
    nivel_nombre = (first_row["nivel"] or "1er Semestre").upper()
    periodo_nombre = first_row["periodo"]
    grupos_nombres = sorted(list(set(r["grupo"] for r in rows if r["grupo"])))
    turnos_nombres = sorted(list(set(r["turno"] for r in rows if r["turno"])))

    info_grupo = ', '.join(grupos_nombres) if grupos_nombres else 'GRUPO A'
    if turnos_nombres:
        info_grupo += f" ({' / '.join(turnos_nombres)})"

    styles = getSampleStyleSheet()

    # 1. Cabecera (Logo a la izquierda + Ficha técnica a la derecha)
    logo = _logo_flowable()
    inst_text = Paragraph(
        "<b>TECNOLÓGICO BOLIVIANO ALEMÁN</b><br/>"
        "<font size=6.5 color='#64748b'>Unidad Académica Cochabamba · Bolivia</font>",
        ParagraphStyle("_inst", fontName="Helvetica", fontSize=8, leading=10, textColor=colors.HexColor("#0b1a30"))
    )

    st_meta_lbl = ParagraphStyle("_ml", fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=colors.HexColor("#0b1a30"))
    st_meta_val = ParagraphStyle("_mv", fontName="Helvetica", fontSize=6.5, leading=8, textColor=colors.HexColor("#0f172a"))

    meta_data = [
        [Paragraph("CARRERA:", st_meta_lbl), Paragraph(carrera_nombre.upper(), st_meta_val)],
        [Paragraph("SEMESTRE / CURSO:", st_meta_lbl), Paragraph(nivel_nombre, st_meta_val)],
        [Paragraph("GRUPO / TURNO:", st_meta_lbl), Paragraph(info_grupo.upper(), st_meta_val)],
        [Paragraph("GESTIÓN:", st_meta_lbl), Paragraph(periodo_nombre.upper(), st_meta_val)],
        [Paragraph("AULA:", st_meta_lbl), Paragraph("AULA 101 / PLANTA BAJA", st_meta_val)],
    ]
    meta_table = Table(meta_data, colWidths=[80, 160])
    meta_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))

    header_tbl = Table(
        [[Table([[logo], [inst_text]], colWidths=[200]), "", meta_table]],
        colWidths=[220, USABLE_WIDTH - 220 - 240, 240]
    )
    header_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))

    story = [header_tbl]
    story.append(Spacer(1, 4))

    # 2. Título Central
    st_title = ParagraphStyle(
        "_tit", fontName="Helvetica-Bold", fontSize=13, leading=15,
        alignment=1, textColor=colors.HexColor("#0b1a30")
    )
    story.append(Paragraph("H &nbsp; O &nbsp; R &nbsp; A &nbsp; R &nbsp; I &nbsp; O &nbsp; &nbsp; D &nbsp; E &nbsp; &nbsp; C &nbsp; L &nbsp; A &nbsp; S &nbsp; E &nbsp; S", st_title))
    story.append(Spacer(1, 6))

    # 3. Matriz Semanal de Horarios (Lunes a Sábado)
    DIAS = [
        (1, "LUNES"),
        (2, "MARTES"),
        (3, "MIÉRCOLES"),
        (4, "JUEVES"),
        (5, "VIERNES"),
        (6, "SÁBADO"),
    ]
    ancho_dias = (USABLE_WIDTH - 76) / 6
    col_widths = [38, 38] + [ancho_dias] * 6

    th_style = ParagraphStyle("_th", fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=colors.white, alignment=1)
    grid_header = [
        Paragraph("De", th_style),
        Paragraph("Hasta", th_style),
        Paragraph("LUNES", th_style),
        Paragraph("MARTES", th_style),
        Paragraph("MIÉRCOLES", th_style),
        Paragraph("JUEVES", th_style),
        Paragraph("VIERNES", th_style),
        Paragraph("SÁBADO", th_style),
    ]

    grid_rows = [grid_header]
    t_styles = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b1a30")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (1, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]

    st_time = ParagraphStyle("_tm", fontName="Helvetica-Bold", fontSize=6.5, leading=8, alignment=1, textColor=colors.HexColor("#0f172a"))
    st_descanso = ParagraphStyle("_dsc", fontName="Helvetica-Oblique", fontSize=6, leading=7, alignment=1, textColor=colors.HexColor("#64748b"))

    for row_idx, item in enumerate(slots_con_descanso, start=1):
        ini, fin, is_descanso = item
        row_cells = [
            Paragraph(ini, st_time),
            Paragraph(fin, st_time),
        ]

        if is_descanso:
            for _ in range(6):
                row_cells.append(Paragraph("DESCANSO", st_descanso))
            t_styles.append(("BACKGROUND", (2, row_idx), (-1, row_idx), colors.HexColor("#f1f5f9")))
        else:
            for col_idx, (dia_num, _) in enumerate(DIAS, start=2):
                materia_match = None
                for m in materias_map.values():
                    for h in m["horarios"]:
                        if h["dia"] == dia_num and h["inicio"] == ini:
                            materia_match = m
                            break
                    if materia_match:
                        break

                if materia_match:
                    st_mat = ParagraphStyle(
                        f"_m_{materia_match['id']}",
                        fontName="Helvetica-Bold",
                        fontSize=6.5,
                        leading=8,
                        alignment=1,
                        textColor=materia_match["color"]["text"],
                    )
                    cell_content = Paragraph(
                        f"<b>{materia_match['nombre']}</b><br/>"
                        f"<font size=5.5>({materia_match['codigo']})</font>",
                        st_mat
                    )
                    row_cells.append(cell_content)
                    t_styles.append(("BACKGROUND", (col_idx, row_idx), (col_idx, row_idx), materia_match["color"]["bg"]))
                else:
                    row_cells.append(Paragraph("", st_time))
                    t_styles.append(("BACKGROUND", (col_idx, row_idx), (col_idx, row_idx), colors.white))

        grid_rows.append(row_cells)

    horario_table = Table(grid_rows, colWidths=col_widths)
    horario_table.setStyle(TableStyle(t_styles))
    story.append(horario_table)
    story.append(Spacer(1, 8))

    # 4. Tabla Inferior de Resumen: Asignaturas, Docentes y Carga Horaria
    st_sec_hdr = ParagraphStyle("_sh", fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=colors.HexColor("#0b1a30"), alignment=1)
    st_sec_hdr_w = ParagraphStyle("_shw", fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=colors.white, alignment=1)

    ancho_col_materia = 210
    ancho_col_docente = 250
    ancho_col_horas = (USABLE_WIDTH - ancho_col_materia - ancho_col_docente) / 3
    sub_widths = [ancho_col_materia, ancho_col_docente, ancho_col_horas, ancho_col_horas, ancho_col_horas]

    summary_rows = [
        [Paragraph("RELACIÓN DE ASIGNATURAS Y DOCENTES", st_sec_hdr_w), "", Paragraph("HORAS SEMANALES", st_sec_hdr_w), "", ""],
        [
            Paragraph("ASIGNATURA", st_sec_hdr),
            Paragraph("DOCENTE", st_sec_hdr),
            Paragraph("TEORÍA", st_sec_hdr),
            Paragraph("PRÁCTICA", st_sec_hdr),
            Paragraph("TOTAL", st_sec_hdr),
        ]
    ]

    summary_styles = [
        ("SPAN", (0, 0), (1, 0)),
        ("SPAN", (2, 0), (4, 0)),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b1a30")),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#e2e8f0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
        ("TOPPADDING", (0, 0), (-1, -1), 1.8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]

    st_doc = ParagraphStyle("_dc", fontName="Helvetica", fontSize=6.5, leading=8, textColor=colors.HexColor("#0f172a"))
    st_hr = ParagraphStyle("_hr", fontName="Helvetica", fontSize=6.5, leading=8, alignment=1, textColor=colors.HexColor("#0f172a"))

    for s_idx, m in enumerate(materias_map.values(), start=2):
        st_mat_badge = ParagraphStyle(
            f"_mb_{m['id']}",
            fontName="Helvetica-Bold",
            fontSize=6.5,
            leading=8,
            textColor=m["color"]["text"],
        )
        cell_asig = Paragraph(f"<b>{m['nombre']}</b> ({m['codigo']})", st_mat_badge)
        cell_doc = Paragraph(m["docente"], st_doc)

        total_h = m["horas"]
        teoria_h = (total_h * 2) // 3
        practica_h = total_h - teoria_h

        summary_rows.append([
            cell_asig,
            cell_doc,
            Paragraph(f"{teoria_h} h", st_hr),
            Paragraph(f"{practica_h} h", st_hr),
            Paragraph(f"<b>{total_h} h</b>", st_hr),
        ])
        summary_styles.append(("BACKGROUND", (0, s_idx), (0, s_idx), m["color"]["bg"]))

    summary_table = Table(summary_rows, colWidths=sub_widths)
    summary_table.setStyle(TableStyle(summary_styles))
    story.append(summary_table)

    # 5. Firmas al pie
    story.append(Spacer(1, 18))
    st_sig = ParagraphStyle("_sg", fontName="Helvetica-Bold", fontSize=7, leading=9, alignment=1, textColor=colors.HexColor("#0b1a30"))
    firmas_tbl = Table(
        [
            ["", ""],
            [Paragraph("COORDINACIÓN ACADÉMICA", st_sig), Paragraph("DIRECCIÓN ACADÉMICA", st_sig)]
        ],
        colWidths=[USABLE_WIDTH * 0.5, USABLE_WIDTH * 0.5],
        rowHeights=[1.0, 12]
    )
    padding_firma = USABLE_WIDTH * 0.15
    firmas_tbl.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (0, 0), 0.8, colors.HexColor("#0b1a30")),
        ("LINEABOVE", (1, 0), (1, 0), 0.8, colors.HexColor("#0b1a30")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("LEFTPADDING", (0, 0), (0, 1), padding_firma),
        ("RIGHTPADDING", (0, 0), (0, 1), padding_firma),
        ("LEFTPADDING", (1, 0), (1, 1), padding_firma),
        ("RIGHTPADDING", (1, 0), (1, 1), padding_firma),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 1), (-1, 1), 3),
    ]))
    story.append(firmas_tbl)

    doc.build(story)
    return buf.getvalue()

