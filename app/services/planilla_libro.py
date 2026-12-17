import io
from datetime import date
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, PageBreak
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.pdf_utils import (
    NARANJA, NARANJA_OSCURO, encabezado_institucional, caja_resumen,
)

NEGRO = colors.HexColor("#111827")
NEGRO_SUAVE = colors.HexColor("#1E293B")

GRIS_FILA  = colors.HexColor("#f8fafc")
GRIS_BORDE = colors.HexColor("#cbd5e0")
BLANCO     = colors.white

DIAS_ES = {0: "L", 1: "M", 2: "Mi", 3: "J", 4: "V", 5: "S", 6: "D"}
SESIONES_POR_PAGINA = 16


def _fmt_fecha(d) -> str:
    if not d:
        return ""
    if isinstance(d, date):
        return f"{d.day:02d}/{d.month:02d}"
    return str(d)[:5]


def _dia_inicial(d) -> str:
    if not d:
        return ""
    if isinstance(d, date):
        return DIAS_ES[d.weekday()]
    return ""


def _encabezado(info: dict) -> list:
    pw = landscape(A4)[0] - 3 * cm
    campos = [
        ("Asignatura",      info.get("asignatura", "")),
        ("Código",          info.get("codigo", "")),
        ("Carrera",         info.get("carrera", "")),
        ("Período",         info.get("periodo", "")),
        ("Docente",         info.get("docente", "—")),
        ("Turno",           info.get("turno", "—")),
        ("Año / Nivel",     info.get("nivel", "—")),
        ("Total inscritos", str(info.get("total_alumnos", 0))),
    ]
    logo_path = Path(__file__).resolve().parents[3] / "fronttecba" / "src" / "img" / "LogoTecbaPdf.png"
    logo_flowable: object = ""
    if logo_path.exists():
        logo_flowable = Image(str(logo_path), width=3.2 * cm, height=1.1 * cm, kind="proportional")

    cab_inst = Table(
        [
            [
                logo_flowable,
                Paragraph(
                    "<b>SGETECBA</b><br/><font size=8 color='#475569'>Sistema de Gestión Estudiantil TECBA</font>",
                    ParagraphStyle("cab_titulo_l", fontName="Helvetica-Bold", fontSize=12, textColor=NEGRO, leading=14),
                ),
                Paragraph(
                    f"<font size=8 color='#475569'>Generado:<br/>{date.today().strftime('%d/%m/%Y')}</font>",
                    ParagraphStyle("cab_fecha_l", fontName="Helvetica", fontSize=8, alignment=2, textColor=colors.HexColor("#475569")),
                ),
            ],
            [
                Paragraph(
                    "LISTA DE ASISTENCIA",
                    ParagraphStyle("cab_banda_l", fontName="Helvetica-Bold", fontSize=10, alignment=1, textColor=colors.white),
                ),
                "",
                "",
            ],
        ],
        colWidths=[3.6 * cm, pw - 6.6 * cm, 3.0 * cm],
    )
    cab_inst.setStyle(TableStyle([
        ("SPAN", (0, 1), (-1, 1)),
        ("BOX", (0, 0), (-1, 0), 1.0, NEGRO),
        ("BACKGROUND", (0, 1), (-1, 1), NEGRO),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, 0), 6),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
        ("TOPPADDING", (0, 1), (-1, 1), 5),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    return [cab_inst, Spacer(1, 0.25 * cm)] + caja_resumen(campos, pw)


def _tabla_asistencia(alumnos, sesiones, desde, hasta, con_datos,
                      asist_map, estados_map):
    bloque = sesiones[desde:hasta]
    n_fechas = len(bloque)
    pw = landscape(A4)[0] - 3 * cm

    w_num  = 0.6 * cm
    w_cod  = 2.0 * cm
    w_nom  = 5.2 * cm
    w_ci   = 2.0 * cm
    w_obs  = 1.4 * cm
    w_disp = pw - w_num - w_cod - w_nom - w_ci - w_obs
    w_col  = max(0.72 * cm, w_disp / max(n_fechas, 1))

    col_widths = [w_num, w_cod, w_nom, w_ci] + [w_col]*n_fechas + [w_obs]

    h1 = ["#", "Código", "Apellidos y Nombres", "C.I."]
    h1 += [_fmt_fecha(s["fecha_clase"]) for s in bloque]
    h1 += ["OBS"]

    h2 = ["", "", "", ""]
    h2 += [_dia_inicial(s["fecha_clase"]) for s in bloque]
    h2 += [""]

    filas = [h1, h2]
    for idx, a in enumerate(alumnos):
        fila = [str(idx+1), a.get("codigo",""), a.get("nombre_completo",""), a.get("cedula_identidad","") or ""]
        for s in bloque:
            if con_datos:
                key = (a["estudiante_id"], s["id"])
                eid = asist_map.get(key)
                if eid is None:
                    celda = "—"
                else:
                    nom = estados_map.get(eid, "").lower()
                    if "present" in nom:                      celda = "A"
                    elif "ausent" in nom or "falta" in nom:  celda = "F"
                    elif "licen" in nom or "justif" in nom:  celda = "L"
                    elif "tard"  in nom:                     celda = "T"
                    else:                                     celda = estados_map.get(eid,"")[:1].upper()
            else:
                celda = ""
            fila.append(celda)
        fila.append("")
        filas.append(fila)

    t = Table(filas, colWidths=col_widths, repeatRows=2)
    COL_F = 4

    estilos = [
        # encabezado fila 1 (fechas)
        ("BACKGROUND",    (0,0), (-1,0),  NEGRO),
        ("TEXTCOLOR",     (0,0), (-1,0),  BLANCO),
        ("FONTNAME",      (0,0), (-1,0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0,0), (-1,0),  7),
        ("ALIGN",         (0,0), (-1,0),  "CENTER"),
        ("VALIGN",        (0,0), (-1,0),  "MIDDLE"),
        # encabezado fila 2 (inicial día)
        ("BACKGROUND",    (0,1), (-1,1),  NEGRO_SUAVE),
        ("TEXTCOLOR",     (0,1), (-1,1),  BLANCO),
        ("FONTNAME",      (0,1), (-1,1),  "Helvetica"),
        ("FONTSIZE",      (0,1), (-1,1),  6),
        ("ALIGN",         (0,1), (-1,1),  "CENTER"),
        ("VALIGN",        (0,1), (-1,1),  "MIDDLE"),
        # datos
        ("FONTSIZE",      (0,2), (-1,-1), 7),
        ("VALIGN",        (0,2), (-1,-1), "MIDDLE"),
        # alineación columnas fijas
        ("ALIGN",         (0,2), (0,-1),  "CENTER"),
        ("ALIGN",         (1,2), (1,-1),  "CENTER"),
        ("ALIGN",         (3,2), (3,-1),  "CENTER"),
        # columnas de fechas
        ("ALIGN",         (COL_F,2), (-2,-1), "CENTER"),
        ("FONTNAME",      (COL_F,2), (-2,-1), "Helvetica-Bold"),
        # grid
        ("GRID",          (0,0), (-1,-1), 0.3, GRIS_BORDE),
        ("LINEBELOW",     (0,1), (-1,1),  1.0, NEGRO),
        # padding
        ("TOPPADDING",    (0,0), (-1,-1), 3),
        ("BOTTOMPADDING", (0,0), (-1,-1), 3),
        ("LEFTPADDING",   (0,0), (-1,-1), 3),
        ("RIGHTPADDING",  (0,0), (-1,-1), 3),
        ("MINROWHEIGHT",  (0,2), (-1,-1), 0.65*cm),
    ]

    # Fondos alternados fila a fila — deben ir ANTES de los colores de asistencia
    # para que los BACKGROUND individuales de asistencia los pisen correctamente.
    for ri in range(len(alumnos)):
        bg = BLANCO if ri % 2 == 0 else GRIS_FILA
        estilos.append(("BACKGROUND", (0, ri + 2), (-1, ri + 2), bg))

    if con_datos:
        for ri, a in enumerate(alumnos):
            rn = ri + 2
            for ci, s in enumerate(bloque):
                key = (a["estudiante_id"], s["id"])
                eid = asist_map.get(key)
                if eid is not None:
                    nom = estados_map.get(eid, "").lower()
                    cn = COL_F + ci
                    if "present" in nom:
                        estilos += [("BACKGROUND",(cn,rn),(cn,rn), colors.HexColor("#86efac")),
                                    ("TEXTCOLOR", (cn,rn),(cn,rn), colors.HexColor("#14532d"))]
                    elif "ausent" in nom or "falta" in nom:
                        estilos += [("BACKGROUND",(cn,rn),(cn,rn), colors.HexColor("#fca5a5")),
                                    ("TEXTCOLOR", (cn,rn),(cn,rn), colors.HexColor("#7f1d1d"))]
                    elif "licen" in nom or "justif" in nom:
                        estilos += [("BACKGROUND",(cn,rn),(cn,rn), colors.HexColor("#7dd3fc")),
                                    ("TEXTCOLOR", (cn,rn),(cn,rn), colors.HexColor("#0c4a6e"))]
                    elif "tard" in nom:
                        estilos += [("BACKGROUND",(cn,rn),(cn,rn), colors.HexColor("#fde047")),
                                    ("TEXTCOLOR", (cn,rn),(cn,rn), colors.HexColor("#713f12"))]

    t.setStyle(TableStyle(estilos))
    return t


def _pie(n_alumnos, styles):
    pie = ParagraphStyle("p", parent=styles["Normal"], fontSize=7,
                         textColor=colors.HexColor("#718096"))
    firmas = Table(
        [["_______________________________","_______________________________","_______________________________"],
         ["Docente Titular","Sello / V°B° Dirección","Asistente Académico"]],
        colWidths=[8*cm, 8*cm, 8*cm])
    firmas.setStyle(TableStyle([
        ("ALIGN",      (0,0),(-1,-1),"CENTER"),
        ("FONTSIZE",   (0,0),(-1,-1), 7),
        ("FONTNAME",   (0,1),(-1,1), "Helvetica-Bold"),
        ("TEXTCOLOR",  (0,0),(-1,-1), colors.HexColor("#4a5568")),
        ("TOPPADDING", (0,1),(-1,1), 3),
    ]))
    leyenda = Paragraph(
        f"Total inscritos: {n_alumnos}   ·   A = Asistió   ·   F = Falta   ·   L = Licencia/Justificado   ·   T = Tardanza",
        pie)
    return [Spacer(1,0.6*cm), firmas, Spacer(1,0.3*cm), leyenda]


def _generar(db: Session, oferta_asignatura_id: int, con_datos: bool) -> bytes:
    info_row = db.execute(text("""
        SELECT asig.nombre AS asignatura, asig.codigo AS codigo,
               c.nombre AS carrera, pa.nombre AS periodo,
               t.nombre AS turno, na.nombre AS nivel,
               CONCAT(d.nombres, ' ', d.apellidos) AS docente
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.asignaturas asig ON asig.id = oa.asignatura_id
        JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
        LEFT JOIN sgetecba.asignaciones_docente ad ON ad.oferta_asignatura_id = oa.id
            AND ad.activo = true AND ad.eliminado_en IS NULL
        LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
        WHERE oa.id = :oid AND oa.eliminado_en IS NULL LIMIT 1
    """), {"oid": oferta_asignatura_id}).mappings().first()

    if not info_row:
        return b""

    filtro_estado = "AND sa.estado_sesion != 'CANCELADA'" if con_datos else ""
    sesiones = db.execute(text(f"""
        SELECT sa.id, sa.fecha_clase
        FROM sgetecba.sesiones_asistencia sa
        WHERE sa.oferta_asignatura_id = :oid
          AND sa.eliminado_en IS NULL
          AND sa.estado_sesion != 'CANCELADA'
          {filtro_estado}
        ORDER BY sa.fecha_clase ASC
    """), {"oid": oferta_asignatura_id}).mappings().all()
    sesiones = [dict(s) for s in sesiones]

    alumnos = db.execute(text("""
        SELECT e.id AS estudiante_id,
               COALESCE(i.codigo_estudiante_origen, e.codigo_estudiante, '') AS codigo,
               e.nombre_completo, e.cedula_identidad
        FROM sgetecba.inscripciones i
        JOIN sgetecba.estudiantes e ON e.id = i.estudiante_id AND e.eliminado_en IS NULL
        WHERE i.oferta_asignatura_id = :oid AND i.eliminado_en IS NULL AND i.activo = true
        ORDER BY e.nombre_completo
    """), {"oid": oferta_asignatura_id}).mappings().all()
    alumnos = [dict(a) for a in alumnos]

    asist_map: dict = {}
    estados_map: dict = {}
    if con_datos and sesiones:
        ids = [s["id"] for s in sesiones]
        rows = db.execute(text("""
            SELECT da.estudiante_id, da.sesion_asistencia_id, da.estado_asistencia_id
            FROM sgetecba.detalle_asistencia da
            WHERE da.sesion_asistencia_id = ANY(:ids) AND da.eliminado_en IS NULL
        """), {"ids": ids}).mappings().all()
        for r in rows:
            asist_map[(r["estudiante_id"], r["sesion_asistencia_id"])] = r["estado_asistencia_id"]
        for r in db.execute(text("SELECT id, nombre FROM sgetecba.estados_asistencia")).mappings().all():
            estados_map[r["id"]] = r["nombre"]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            leftMargin=1.5*cm, rightMargin=1.5*cm,
                            topMargin=1.5*cm, bottomMargin=1.5*cm)
    styles = getSampleStyleSheet()
    info = {
        "asignatura":    info_row["asignatura"] or "",
        "codigo":        info_row["codigo"] or "",
        "carrera":       info_row["carrera"] or "",
        "periodo":       info_row["periodo"] or "",
        "turno":         info_row["turno"] or "—",
        "nivel":         info_row["nivel"] or "—",
        "docente":       info_row["docente"] or "—",
        "total_alumnos": len(alumnos),
    }

    elementos = _encabezado(info)

    if not sesiones:
        nd = ParagraphStyle("nd", parent=styles["Normal"], fontSize=10,
                            textColor=colors.HexColor("#718096"), alignment=1)
        elementos += [Spacer(1,1*cm),
                      Paragraph("No hay sesiones registradas para esta oferta.", nd)]
    else:
        total = len(sesiones)
        inicio = 0
        primera = True
        while inicio < total:
            fin = min(inicio + SESIONES_POR_PAGINA, total)
            if not primera:
                elementos.append(PageBreak())
                elementos += _encabezado(info)
            elementos.append(_tabla_asistencia(
                alumnos, sesiones, inicio, fin,
                con_datos, asist_map, estados_map))
            inicio = fin
            primera = False

    elementos += _pie(len(alumnos), styles)
    doc.build(elementos)
    buf.seek(0)
    return buf.read()


def generar_planilla_libro(db: Session, oferta_asignatura_id: int) -> bytes:
    return _generar(db, oferta_asignatura_id, con_datos=False)


def generar_historial_libro(db: Session, oferta_asignatura_id: int) -> bytes:
    return _generar(db, oferta_asignatura_id, con_datos=True)
