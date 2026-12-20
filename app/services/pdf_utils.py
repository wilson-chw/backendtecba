import os
from datetime import date
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Image, Paragraph, Spacer, Table, TableStyle

NARANJA        = colors.HexColor("#f25a23")
NARANJA_CLARO  = colors.HexColor("#fde8e0")
NARANJA_PALIDO = colors.HexColor("#fff5f0")   # fondo del membrete
NARANJA_OSCURO = colors.HexColor("#c94c1c")
GRIS_TEXTO     = colors.HexColor("#64748b")
GRIS_BORDE_UI  = colors.HexColor("#e2e8f0")
NEGRO          = colors.HexColor("#0f172a")
BLANCO         = colors.white

_LOGO_PATH = str(
    Path(__file__).resolve().parent.parent.parent.parent
    / "fronttecba" / "src" / "img" / "LogoNegro.png"
)


def _logo_img(height: float = 2.0 * cm):
    if not os.path.exists(_LOGO_PATH):
        return None
    try:
        from PIL import Image as PILImage
        with PILImage.open(_LOGO_PATH) as pil_img:
            w_px, h_px = pil_img.size
        aspect = w_px / h_px
        return Image(_LOGO_PATH, height=height, width=height * aspect)
    except Exception:
        return Image(_LOGO_PATH, height=height, width=height * 3.5)


def encabezado_institucional(ancho: float, titulo: str) -> list:
    """
    Formal institutional header (two-tone letterhead style):
      Row 1 — cream background with orange border (top/left/right):
              logo | institution name | generation date
      Row 2 — full-width orange band with white centered title
    ancho: usable page width in points.
    """
    styles = getSampleStyleSheet()
    st_marca = ParagraphStyle("_hm", parent=styles["Normal"], fontSize=14,
                              fontName="Helvetica-Bold", textColor=NARANJA, leading=17)
    st_sis   = ParagraphStyle("_hs", parent=styles["Normal"], fontSize=9,
                              textColor=GRIS_TEXTO, leading=12)
    st_fecha = ParagraphStyle("_hf", parent=styles["Normal"], fontSize=8,
                              textColor=GRIS_TEXTO, alignment=2)
    st_band  = ParagraphStyle("_hb", parent=styles["Normal"], fontSize=11,
                              fontName="Helvetica-Bold", textColor=BLANCO,
                              alignment=1, leading=14)

    fecha_txt = date.today().strftime("%d/%m/%Y")
    # Logo a 1.3 cm de alto; el ancho se calcula automáticamente por aspecto (~5.2 cm)
    logo = _logo_img(1.3 * cm)

    inst_content = [
        Paragraph("SGETECBA", st_marca),
        Paragraph("Sistema de Gestión Estudiantil TECBA", st_sis),
    ]
    fecha_cell = Paragraph(f"Generado:<br/>{fecha_txt}", st_fecha)

    if logo:
        col_l = logo.drawWidth + 0.5 * cm  # columna justo más ancha que el logo
        col_d = 3.2 * cm
        col_c = ancho - col_l - col_d
        row_data = [[logo, inst_content, fecha_cell]]
        cw = [col_l, col_c, col_d]
    else:
        col_d = 3.2 * cm
        col_c = ancho - col_d
        row_data = [[inst_content, fecha_cell]]
        cw = [col_c, col_d]

    # Fila 1: membrete con fondo crema y borde naranja (sin borde inferior — la banda lo cierra)
    t_inst = Table(row_data, colWidths=cw)
    t_inst.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0), NARANJA_PALIDO),
        ("LINEABOVE",     (0, 0), (-1, 0), 1.5, NARANJA),
        ("LINEBEFORE",    (0, 0), (0, 0),  1.5, NARANJA),
        ("LINEAFTER",     (-1, 0), (-1, 0), 1.5, NARANJA),
        ("VALIGN",        (0, 0), (-1, 0), "MIDDLE"),
        ("LEFTPADDING",   (0, 0), (-1, 0), 8),
        ("RIGHTPADDING",  (0, 0), (-1, 0), 8),
        ("TOPPADDING",    (0, 0), (-1, 0), 8),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
    ]))

    # Fila 2: banda naranja con título centrado en blanco
    t_band = Table([[Paragraph(titulo.upper(), st_band)]], colWidths=[ancho])
    t_band.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (0, 0), NARANJA),
        ("TOPPADDING",    (0, 0), (0, 0), 6),
        ("BOTTOMPADDING", (0, 0), (0, 0), 6),
        ("LEFTPADDING",   (0, 0), (0, 0), 0),
        ("RIGHTPADDING",  (0, 0), (0, 0), 0),
    ]))

    return [t_inst, t_band, Spacer(1, 0.3 * cm)]


def caja_resumen(campos: list[tuple[str, str]], ancho: float) -> list:
    """
    Summary box with (label, value) pairs displayed in a 4-column grid.
    Returns a list of flowables to append to the PDF story.
    """
    if not campos:
        return []

    styles = getSampleStyleSheet()
    st_lbl = ParagraphStyle("_rl", parent=styles["Normal"], fontSize=7,
                            fontName="Helvetica-Bold", textColor=GRIS_TEXTO)
    st_val = ParagraphStyle("_rv", parent=styles["Normal"], fontSize=9,
                            fontName="Helvetica-Bold", textColor=NEGRO)

    N = 4
    rows: list[list] = []
    for i in range(0, len(campos), N):
        chunk = list(campos[i:i + N])
        while len(chunk) < N:
            chunk.append(("", ""))
        rows.append([Paragraph(lbl, st_lbl)      for lbl, _   in chunk])
        rows.append([Paragraph(str(val), st_val) for _,   val in chunk])

    col_w = ancho / N
    t = Table(rows, colWidths=[col_w] * N)

    ts: list = [
        ("BACKGROUND",    (0, 0), (-1, -1), NARANJA_CLARO),
        ("BOX",           (0, 0), (-1, -1), 1.2, NARANJA),
        ("LEFTPADDING",   (0, 0), (-1, -1), 8),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 8),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
    ]
    for i in range(0, len(rows), 2):
        ts += [("TOPPADDING",    (0, i), (-1, i), 5),
               ("BOTTOMPADDING", (0, i), (-1, i), 1)]
    for i in range(1, len(rows), 2):
        ts += [("TOPPADDING",    (0, i), (-1, i), 1),
               ("BOTTOMPADDING", (0, i), (-1, i), 6)]
    for c in range(1, N):
        ts.append(("LINEBEFORE", (c, 0), (c, -1), 0.5, NARANJA))
    t.setStyle(TableStyle(ts))
    return [t, Spacer(1, 0.35 * cm)]
