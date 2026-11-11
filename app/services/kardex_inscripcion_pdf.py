import io
import os
from datetime import date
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

# Paleta de colores acorde a la identidad institucional de TECBA
NAVY = colors.HexColor("#0b1a30")
GRIS_TEXTO = colors.HexColor("#475569")
GRIS_BORDE = colors.HexColor("#cbd5e1")
GRIS_FILA = colors.HexColor("#f1f5f9")
BLANCO = colors.white
NEGRO = colors.HexColor("#0f172a")

# Ruta del logotipo oficial de TECBA
_ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
_LOGO_OFFICIAL_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaPdf.png")
_LOGO_ALT_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoTecbaOficial.png")
_LOGO_NEGRO_PATH = str(_ROOT_DIR / "frontend" / "src" / "img" / "LogoNegro.png")


def formatear_curso(nivel_nombre: str | None) -> str:
    """Normaliza el curso académico según la modalidad (semestre, año, módulo)."""
    if not nivel_nombre:
        return "—"
    txt = nivel_nombre.strip().lower()
    if "1" in txt and ("sem" in txt or "primer" in txt):
        return "PRIMER SEMESTRE"
    if "2" in txt and ("sem" in txt or "segund" in txt):
        return "SEGUNDO SEMESTRE"
    if "3" in txt and ("sem" in txt or "tercer" in txt):
        return "TERCER SEMESTRE"
    if "4" in txt and ("sem" in txt or "cuart" in txt):
        return "CUARTO SEMESTRE"
    if "5" in txt and ("sem" in txt or "quint" in txt):
        return "QUINTO SEMESTRE"
    if "6" in txt and ("sem" in txt or "sext" in txt):
        return "SEXTO SEMESTRE"
    if "1" in txt and ("año" in txt or "ano" in txt):
        return "PRIMER AÑO"
    if "2" in txt and ("año" in txt or "ano" in txt):
        return "SEGUNDO AÑO"
    if "3" in txt and ("año" in txt or "ano" in txt):
        return "TERCER AÑO"
    if "4" in txt and ("año" in txt or "ano" in txt):
        return "CUARTO AÑO"
    if "5" in txt and ("año" in txt or "ano" in txt):
        return "QUINTO AÑO"
    return nivel_nombre.strip().upper()


def formatear_turno(m: dict) -> str:
    """Formatea Turno + Grupo + Horario (ej: 'TARDE-A 15:30–17:00' o 'MAÑANA-A 08:30–10:00')."""
    turno = (m.get("turno_nombre") or "").strip()
    grupo = (m.get("grupo_nombre") or "").strip()
    for prefix in ["Grupo ", "grupo ", "GRUPO "]:
        if grupo.startswith(prefix):
            grupo = grupo[len(prefix):].strip()
            break
    if turno and grupo:
        base = f"{turno.upper()}-{grupo.upper()}"
    elif turno:
        base = turno.upper()
    elif grupo:
        base = grupo.upper()
    else:
        base = "POR ASIGNAR"

    # Horas de la materia
    horas = m.get("horas_rango") or ""
    if not horas and m.get("horario") and m.get("horario") != "Por asignar":
        partes = m["horario"].split(" ")
        horas = partes[-1] if len(partes) > 1 else m["horario"]

    if horas:
        return f"{base} {horas}"
    return base


def _logo_flowable(height: float = 30.0):
    """Carga el logo oficial de TECBA a color nítido sobre fondo blanco para PDF."""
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


def _crear_bloque_programacion(data: Dict[str, Any], tipo_copia: str, ancho: float, num_materias: int) -> list:
    """Genera un bloque idéntico de Programación Estudiantil para ser impreso."""
    styles = getSampleStyleSheet()

    # Si hay muchas materias (e.g. >= 9), compactamos ligeramente la tipografía y paddings
    muchas_materias = num_materias >= 9
    fs_th = 6.0 if muchas_materias else 6.5
    fs_td = 6.0 if muchas_materias else 6.5
    pad_v = 1.2 if muchas_materias else 2.0
    sig_space = 16 if muchas_materias else 24

    st_title = ParagraphStyle(
        f"_title_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=12, leading=14, alignment=1, textColor=NAVY,
    )
    st_sub = ParagraphStyle(
        f"_sub_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=6.5, leading=8, textColor=GRIS_TEXTO,
    )
    st_lbl = ParagraphStyle(
        f"_lbl_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=7, leading=9, textColor=NAVY,
    )
    st_val = ParagraphStyle(
        f"_val_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica",
        fontSize=7, leading=9, textColor=NEGRO,
    )
    st_th = ParagraphStyle(
        f"_th_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=fs_th, leading=fs_th + 1.5, textColor=BLANCO, alignment=1,
    )
    st_th_l = ParagraphStyle(
        f"_th_l_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=fs_th, leading=fs_th + 1.5, textColor=BLANCO, alignment=0,
    )
    st_td = ParagraphStyle(
        f"_td_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica",
        fontSize=fs_td, leading=fs_td + 1.5, textColor=NEGRO, alignment=1,
    )
    st_td_l = ParagraphStyle(
        f"_td_l_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica",
        fontSize=fs_td, leading=fs_td + 1.5, textColor=NEGRO, alignment=0,
    )
    st_sig = ParagraphStyle(
        f"_sig_{tipo_copia}", parent=styles["Normal"], fontName="Helvetica-Bold",
        fontSize=7.5, leading=9, textColor=NAVY, alignment=1,
    )

    flowables = []

    # 1. Cabecera con Logotipo y Título centrado
    # Logo más grande y nítido (40pt de alto → ~80pt de ancho para aspecto 2:1)
    logo = _logo_flowable(40.0)
    col_l = 100.0
    col_c = ancho - 100.0
    header_table = Table(
        [[logo, Paragraph("PROGRAMACION ESTUDIANTIL", st_title)]],
        colWidths=[col_l, col_c]
    )
    header_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, 0), "LEFT"),
        ("ALIGN", (1, 0), (1, 0), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    flowables.append(header_table)

    # 2. Subtítulo que indica el destino de la copia (e.g. COPIA PERSONAL COCHABAMBA / COPIA ESTUDIANTE)
    flowables.append(Paragraph(tipo_copia.upper(), st_sub))
    flowables.append(Spacer(1, 1.5))

    # Barra horizontal superior
    line1 = Table([[""]], colWidths=[ancho], rowHeights=[1.2])
    line1.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NAVY),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    flowables.append(line1)
    flowables.append(Spacer(1, 2))

    # 3. Datos del Estudiante, Carrera y Gestión
    est = data.get("estudiante", {})
    car = data.get("carrera", {})
    per = data.get("periodo", {})

    ci = str(est.get("cedula_identidad") or "").strip()
    ext = str(est.get("emision_ci") or est.get("extension_ci") or "").strip()
    ci_texto = f"{ci} {ext}".strip() if ext else ci

    gestion = ""
    if per.get("fecha_inicio"):
        try:
            gestion = per["fecha_inicio"][:4]
        except Exception:
            pass
    if not gestion:
        gestion = str(date.today().year)

    info_data = [
        [
            Paragraph("<b>ESTUDIANTE:</b>", st_lbl),
            Paragraph(str(est.get("nombre_completo") or "—").upper(), st_val),
            Paragraph("<b>CARNET DE IDENTIDAD:</b>", st_lbl),
            Paragraph(ci_texto or "—", st_val),
        ],
        [
            Paragraph("<b>CARRERA:</b>", st_lbl),
            Paragraph(str(car.get("nombre") or "—").upper(), st_val),
            Paragraph("<b>GESTION:</b>", st_lbl),
            Paragraph(gestion, st_val),
        ],
    ]
    info_table = Table(info_data, colWidths=[70, (ancho - 70 - 110 - 70), 110, 70])
    info_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
    ]))
    flowables.append(info_table)
    flowables.append(Spacer(1, 2))

    # Barra horizontal bajo datos
    line2 = Table([[""]], colWidths=[ancho], rowHeights=[1.0])
    line2.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NAVY),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    flowables.append(line2)
    flowables.append(Spacer(1, 3))

    # 4. Tabla de Materias inscritas
    # Columnas: N | MATERIA | SIGLA | CURSO | TURNO | INICIO | FIN
    col_w = [18, 198, 48, 62, 118, 58, 58]  # Sum = 560
    th_row = [
        Paragraph("N", st_th),
        Paragraph("MATERIA", st_th_l),
        Paragraph("SIGLA", st_th),
        Paragraph("CURSO", st_th),
        Paragraph("TURNO", st_th),
        Paragraph("INICIO", st_th),
        Paragraph("FIN", st_th),
    ]
    t_rows = [th_row]

    f_inicio = per.get("fecha_inicio") or "—"
    f_fin = per.get("fecha_fin") or "—"

    materias = data.get("materias", [])
    for idx, m in enumerate(materias, start=1):
        t_rows.append([
            Paragraph(str(idx), st_td),
            Paragraph(str(m.get("nombre") or "").upper(), st_td_l),
            Paragraph(str(m.get("codigo") or "").upper(), st_td),
            Paragraph(formatear_curso(m.get("nivel_nombre")), st_td),
            Paragraph(formatear_turno(m), st_td),
            Paragraph(str(f_inicio), st_td),
            Paragraph(str(f_fin), st_td),
        ])

    table_mat = Table(t_rows, colWidths=col_w, repeatRows=1)
    t_style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), BLANCO),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.3, GRIS_BORDE),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
        ("TOPPADDING", (0, 0), (-1, -1), pad_v),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
    ]
    for r_idx in range(1, len(t_rows)):
        if r_idx % 2 == 0:
            t_style.append(("BACKGROUND", (0, r_idx), (-1, r_idx), GRIS_FILA))
    table_mat.setStyle(TableStyle(t_style))
    flowables.append(table_mat)

    # 5. Firmas (Coordinación Académica y Estudiante)
    # Espacio amplio y generoso para que puedan firmar a mano cómodamente
    if num_materias <= 5:
        espacio_firmas = 64
    elif num_materias <= 7:
        espacio_firmas = 52
    elif num_materias <= 8:
        espacio_firmas = 42
    else:
        espacio_firmas = 30
    flowables.append(Spacer(1, espacio_firmas))

    # Tabla de firmas: línea horizontal + etiqueta centrada debajo
    # 2 columnas (izq: Coord Acad, der: Estudiante) con padding interior para centrar la línea
    ancho_firma = ancho * 0.36
    padding_firma = (ancho * 0.5 - ancho_firma) / 2

    firmas = Table(
        [
            # Fila 0: líneas de firma
            ["", ""],
            # Fila 1: etiquetas bajo la línea
            [
                Paragraph("COORDINACION ACADEMICA", st_sig),
                Paragraph("ESTUDIANTE", st_sig),
            ],
        ],
        colWidths=[ancho * 0.5, ancho * 0.5],
        rowHeights=[1.5, 14],
    )
    firmas.setStyle(TableStyle([
        # Líneas horizontales sobre cada firma (fila 0, col 0 y col 1)
        ("LINEABOVE", (0, 0), (0, 0), 0.8, NEGRO),
        ("LINEABOVE", (1, 0), (1, 0), 0.8, NEGRO),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("LEFTPADDING", (0, 0), (0, 1), padding_firma),
        ("RIGHTPADDING", (0, 0), (0, 1), padding_firma),
        ("LEFTPADDING", (1, 0), (1, 1), padding_firma),
        ("RIGHTPADDING", (1, 0), (1, 1), padding_firma),
        ("TOPPADDING", (0, 0), (-1, 0), 0),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 0),
        ("TOPPADDING", (0, 1), (-1, 1), 3),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 0),
    ]))
    flowables.append(firmas)

    return flowables


def generar_kardex_inscripcion_pdf(data: Dict[str, Any]) -> bytes:
    """
    Genera el PDF oficial de 'PROGRAMACION ESTUDIANTIL' en formato Letter/A4,
    duplicado 2 veces en la misma página (Copia Personal Cochabamba y Copia Estudiante)
    con línea guía de corte en el medio.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=26,
        rightMargin=26,
        topMargin=16,
        bottomMargin=16,
        title=f"Programacion Estudiantil - {data.get('numero_matricula', '')}",
        author="SGETECBA",
    )
    ancho = letter[0] - 52  # 560 pt

    materias = data.get("materias", [])
    num_materias = len(materias)

    story = []
    # Copia 1: Copia Institucional / Personal Cochabamba
    story.extend(_crear_bloque_programacion(data, "COPIA PERSONAL COCHABAMBA", ancho, num_materias))

    # Línea de corte punteada con tijera
    cut_pad = 8 if num_materias >= 9 else 12
    story.append(Spacer(1, cut_pad))
    st_cut = ParagraphStyle(
        "_cut", fontName="Helvetica", fontSize=6.5,
        textColor=colors.HexColor("#94a3b8"), alignment=1, leading=8,
    )
    story.append(Paragraph(
        "✂ - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - ✂",
        st_cut,
    ))
    story.append(Spacer(1, cut_pad))

    # Copia 2: Copia Estudiante
    story.extend(_crear_bloque_programacion(data, "COPIA ESTUDIANTE", ancho, num_materias))

    doc.build(story)
    return buf.getvalue()
