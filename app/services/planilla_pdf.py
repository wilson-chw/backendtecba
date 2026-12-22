import io
from datetime import date
from html import escape
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.pdf_utils import (
    NARANJA, encabezado_institucional, caja_resumen,
)

_PW = landscape(A4)[0] - 3 * cm  # usable width: 1.5 cm margins each side


def _marca_asistencia(codigo: str | None, nombre: str | None) -> str:
    estado = f"{codigo or ''} {nombre or ''}".upper()
    if "PRESENT" in estado:
        return "P"
    if "AUSENT" in estado or "FALTA" in estado:
        return "F"
    if "TARD" in estado or "RETRAS" in estado:
        return "R"
    if "LICEN" in estado or "JUSTIF" in estado:
        return "L"
    return ""


def _cabecera_nomina(oferta, horarios_str: str, total_alumnos: int, pw: float) -> list:
    negro = colors.HexColor("#111827")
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
                    ParagraphStyle("cab_titulo_nomina", fontName="Helvetica-Bold", fontSize=12, textColor=negro, leading=14),
                ),
                Paragraph(
                    f"<font size=8 color='#475569'>Generado:<br/>{date.today().strftime('%d/%m/%Y')}</font>",
                    ParagraphStyle("cab_fecha_nomina", fontName="Helvetica", fontSize=8, alignment=2, textColor=colors.HexColor("#475569")),
                ),
            ],
            [Paragraph(
                "NÓMINA OFICIAL Y CONTROL DE ASISTENCIA",
                ParagraphStyle("cab_banda_nomina", fontName="Helvetica-Bold", fontSize=10, alignment=1, textColor=colors.white),
            ), "", ""],
        ],
        colWidths=[3.6 * cm, pw - 6.6 * cm, 3.0 * cm],
    )
    cab_inst.setStyle(TableStyle([
        ("SPAN", (0, 1), (-1, 1)),
        ("BOX", (0, 0), (-1, 0), 1.0, negro),
        ("BACKGROUND", (0, 1), (-1, 1), negro),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, 0), 6),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
        ("TOPPADDING", (0, 1), (-1, 1), 5),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    resumen = caja_resumen([
        ("Materia", f"{oferta['asignatura_codigo'] or ''} - {oferta['asignatura_nombre']}"),
        ("Carrera", oferta["carrera_nombre"] or "—"),
        ("Docente", oferta["docente_nombre"] or "Por asignar"),
        ("Semestre", oferta["nivel_nombre"] or "—"),
        ("Grupo", oferta["grupo_nombre"] or "—"),
        ("Turno", oferta["turno_nombre"] or "—"),
        ("Horario", horarios_str),
        ("Inscritos", f"{total_alumnos} estudiantes"),
    ], pw)
    return [cab_inst, Spacer(1, 0.25 * cm), *resumen]


def generar_planilla_sesion(db: Session, sesion_id: int) -> bytes:
    sesion = db.execute(text("""
        SELECT
            sa.id,
            sa.fecha_clase,
            sa.hora_inicio,
            sa.hora_fin,
            sa.estado_sesion,
            a.nombre        AS asignatura_nombre,
            c.nombre        AS carrera_nombre,
            pa.nombre       AS periodo_nombre,
            t.nombre        AS turno_nombre,
            CONCAT(d.nombres, ' ', d.apellidos) AS docente_nombre
        FROM sgetecba.sesiones_asistencia sa
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.asignaciones_docente ad ON ad.id = sa.asignacion_docente_id
        LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
        WHERE sa.id = :sid AND sa.eliminado_en IS NULL
        LIMIT 1
    """), {"sid": sesion_id}).mappings().first()

    if not sesion:
        return b""

    alumnos = db.execute(text("""
        SELECT
            ROW_NUMBER() OVER (ORDER BY e.nombre_completo) AS nro,
            COALESCE(i.codigo_estudiante_origen, e.codigo_estudiante, '') AS codigo,
            e.nombre_completo,
            e.cedula_identidad
        FROM sgetecba.inscripciones i
        JOIN sgetecba.estudiantes e ON e.id = i.estudiante_id
        JOIN sgetecba.sesiones_asistencia sa ON sa.oferta_asignatura_id = i.oferta_asignatura_id
        WHERE sa.id = :sid
          AND i.eliminado_en IS NULL
          AND i.activo = true
          AND e.eliminado_en IS NULL
        ORDER BY e.nombre_completo
    """), {"sid": sesion_id}).all()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
    )

    elementos = []

    fecha_str = ""
    if sesion["fecha_clase"]:
        f: date = sesion["fecha_clase"]
        fecha_str = f"{f.day:02d}/{f.month:02d}/{f.year}"

    hora_str = ""
    if sesion["hora_inicio"] and sesion["hora_fin"]:
        hora_str = f"{str(sesion['hora_inicio'])[:5]} – {str(sesion['hora_fin'])[:5]}"

    elementos += encabezado_institucional(_PW, "Planilla de Asistencia")
    elementos += caja_resumen([
        ("Materia",  sesion["asignatura_nombre"] or "—"),
        ("Carrera",  sesion["carrera_nombre"] or "—"),
        ("Docente",  sesion["docente_nombre"] or "—"),
        ("Período",  sesion["periodo_nombre"] or "—"),
        ("Fecha",    fecha_str or "—"),
        ("Horario",  hora_str or "—"),
        ("Turno",    sesion["turno_nombre"] or "—"),
        ("Estado",   sesion["estado_sesion"] or "—"),
    ], _PW)

    cabecera = [["#", "Código", "Nombre Completo", "C.I.", "Firma"]]
    filas = cabecera + [
        [str(r[0]), r[1] or "", r[2] or "", r[3] or "", ""]
        for r in alumnos
    ]

    tabla_alumnos = Table(
        filas,
        colWidths=[1 * cm, 3 * cm, 11 * cm, 3.5 * cm, 9 * cm],
        repeatRows=1,
    )
    tabla_alumnos.setStyle(TableStyle([
        ("FONTNAME",      (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, -1), 9),
        ("BACKGROUND",    (0, 0), (-1, 0), NARANJA),
        ("TEXTCOLOR",     (0, 0), (-1, 0), colors.white),
        ("ALIGN",         (0, 0), (1, -1), "CENTER"),
        ("ALIGN",         (3, 0), (3, -1), "CENTER"),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.white, colors.HexColor("#F8F9FA")]),
        ("GRID",          (0, 0), (-1, -1), 0.4, colors.HexColor("#DEE2E6")),
        ("LINEBELOW",     (0, 0), (-1, 0), 1, NARANJA),
        ("TOPPADDING",    (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("MINROWHEIGHT",  (0, 1), (-1, -1), 1 * cm),
    ]))
    elementos.append(tabla_alumnos)

    elementos.append(Spacer(1, 1 * cm))
    firmas = Table(
        [["_______________________________", "", "_______________________________"],
         ["Firma del Docente", "", "Sello / V°B° Secretaría"]],
        colWidths=[8 * cm, 8 * cm, 8 * cm],
    )
    firmas.setStyle(TableStyle([
        ("ALIGN",    (0, 0), (-1, -1), "CENTER"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("TOPPADDING", (0, 1), (-1, 1), 2),
    ]))
    elementos.append(firmas)

    doc.build(elementos)
    buffer.seek(0)
    return buffer.read()


def generar_planilla_asistencia_oferta(db: Session, oferta_id: int) -> bytes:
    oferta = db.execute(text("""
        SELECT
            oa.id,
            a.codigo        AS asignatura_codigo,
            a.nombre        AS asignatura_nombre,
            c.nombre        AS carrera_nombre,
            f.nombre        AS facultad_nombre,
            pa.nombre       AS periodo_nombre,
            na.nombre       AS nivel_nombre,
            t.nombre        AS turno_nombre,
            g.nombre        AS grupo_nombre,
            CONCAT(d.nombres, ' ', d.apellidos) AS docente_nombre
        FROM sgetecba.ofertas_asignaturas oa
        JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
        LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
        LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id
        LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
        LEFT JOIN sgetecba.niveles_academicos na ON na.id = oa.nivel_academico_id
        LEFT JOIN sgetecba.turnos t ON t.id = oa.turno_id
        LEFT JOIN sgetecba.grupos g ON g.id = oa.grupo_id
        LEFT JOIN sgetecba.asignaciones_docente ad ON ad.oferta_asignatura_id = oa.id AND ad.activo = true AND ad.eliminado_en IS NULL
        LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
        WHERE oa.id = :oid AND oa.eliminado_en IS NULL
        LIMIT 1
    """), {"oid": oferta_id}).mappings().first()

    if not oferta:
        return b""

    # Horarios de la oferta
    h_rows = db.execute(text("""
        SELECT dia_semana, hora_inicio, hora_fin
        FROM sgetecba.horario_clases
        WHERE oferta_asignatura_id = :oid AND eliminado_en IS NULL AND activo = true
        ORDER BY dia_semana, hora_inicio
    """), {"oid": oferta_id}).mappings().all()

    sesiones_rows = db.execute(text("""
        SELECT id, fecha_clase, hora_inicio, hora_fin
        FROM sgetecba.sesiones_asistencia
        WHERE oferta_asignatura_id = :oid
          AND eliminado_en IS NULL
          AND estado_sesion != 'CANCELADA'
        ORDER BY fecha_clase ASC, hora_inicio ASC
    """), {"oid": oferta_id}).mappings().all()
    sesiones = [dict(row) for row in sesiones_rows]

    dias_map = {1: "Lun", 2: "Mar", 3: "Mié", 4: "Jue", 5: "Vie", 6: "Sáb", 7: "Dom"}
    horarios_str = ", ".join(
        f"{dias_map.get(hr['dia_semana'], '')} {str(hr['hora_inicio'])[:5]}-{str(hr['hora_fin'])[:5]}"
        for hr in h_rows
    ) if h_rows else "Sin horario configurado"

    alumnos = db.execute(text("""
        SELECT
            e.id AS estudiante_id,
            ROW_NUMBER() OVER (ORDER BY e.nombre_completo ASC) AS nro,
            COALESCE(e.codigo_estudiante, '') AS codigo,
            COALESCE(e.nombre_completo, CONCAT(e.nombres, ' ', e.apellido_paterno)) AS nombre_completo,
            COALESCE(e.cedula_identidad, '—') AS ci
        FROM sgetecba.inscripciones i
        JOIN sgetecba.estudiantes e ON e.id = i.estudiante_id AND e.eliminado_en IS NULL
        WHERE i.oferta_asignatura_id = :oid
          AND i.eliminado_en IS NULL
          AND i.activo = true
        ORDER BY e.nombre_completo ASC
    """), {"oid": oferta_id}).mappings().all()

    session_ids = [int(row["id"]) for row in sesiones]
    estudiante_ids = [int(row["estudiante_id"]) for row in alumnos]
    detalles = []
    if session_ids and estudiante_ids:
        detalles = db.execute(text("""
            SELECT da.estudiante_id, da.sesion_asistencia_id,
                   da.observacion, ea.codigo, ea.nombre AS estado,
                   ea.cuenta_como_falta
            FROM sgetecba.detalle_asistencia da
            LEFT JOIN sgetecba.estados_asistencia ea ON ea.id = da.estado_asistencia_id
            WHERE da.eliminado_en IS NULL
              AND da.estudiante_id = ANY(:estudiante_ids)
              AND da.sesion_asistencia_id = ANY(:session_ids)
        """), {"estudiante_ids": estudiante_ids, "session_ids": session_ids}).mappings().all()
    asistencia_por_celda = {
        (int(row["estudiante_id"]), int(row["sesion_asistencia_id"])): row
        for row in detalles
    }

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=1.2 * cm,
        rightMargin=1.2 * cm,
        topMargin=1.2 * cm,
        bottomMargin=1.2 * cm,
    )
    pw = landscape(A4)[0] - 2.4 * cm

    def fila_asistencia(alumno, bloque_sesiones):
        marks = []
        observaciones = []
        marcados = 0
        cuentan_presentes = 0
        conteos = {"P": 0, "F": 0, "R": 0, "L": 0}
        for session in sesiones:
            detail = asistencia_por_celda.get((int(alumno["estudiante_id"]), int(session["id"])))
            marca = _marca_asistencia(detail["codigo"], detail["estado"]) if detail else ""
            if marca:
                conteos[marca] += 1
                marcados += 1
                if detail["cuenta_como_falta"] is False:
                    cuentan_presentes += 1
            if detail and detail["observacion"]:
                fecha_obs = session["fecha_clase"].strftime("%d/%m/%Y") if session["fecha_clase"] else ""
                observaciones.append(f"{fecha_obs}: {detail['observacion']}")
        for session in bloque_sesiones:
            detail = asistencia_por_celda.get((int(alumno["estudiante_id"]), int(session["id"])))
            marks.append(_marca_asistencia(detail["codigo"], detail["estado"]) if detail else "")
        porcentaje = round(cuentan_presentes * 100 / marcados) if marcados else 0
        resumen = f"P:{conteos['P']} F:{conteos['F']} R:{conteos['R']} L:{conteos['L']} · {porcentaje}%"
        if observaciones:
            resumen += "<br/>" + "<br/>".join(escape(obs) for obs in observaciones)
        resumen_cell = Paragraph(
            resumen,
            ParagraphStyle("resumen_asistencia", fontName="Helvetica", fontSize=6, leading=7),
        )
        return [str(alumno["nro"]), str(alumno["ci"]), str(alumno["codigo"]), str(alumno["nombre_completo"])] + marks + [resumen_cell]

    def fila_planilla(alumno, bloque_sesiones):
        row = fila_asistencia(alumno, bloque_sesiones)
        resumen_cell = row.pop()
        row.extend([""] * (NUM_CASILLAS - len(bloque_sesiones)))
        row.append(resumen_cell)
        return row

    def colorear_marcas(tabla, bloque_sesiones):
        fondos = {
            "P": colors.HexColor("#22a06b"),
            "F": colors.HexColor("#d9534f"),
            "R": colors.HexColor("#e6ad25"),
            "L": colors.HexColor("#4f81bd"),
        }
        comandos = []
        for fila_idx, alumno in enumerate(alumnos, start=2):
            for sesion_idx, session in enumerate(bloque_sesiones):
                detail = asistencia_por_celda.get((int(alumno["estudiante_id"]), int(session["id"])))
                marca = _marca_asistencia(detail["codigo"], detail["estado"]) if detail else ""
                if marca in fondos:
                    columna_idx = 4 + sesion_idx
                    comandos.extend([
                        ("BACKGROUND", (columna_idx, fila_idx), (columna_idx, fila_idx), fondos[marca]),
                        ("TEXTCOLOR", (columna_idx, fila_idx), (columna_idx, fila_idx), colors.white),
                        ("FONTNAME", (columna_idx, fila_idx), (columna_idx, fila_idx), "Helvetica-Bold"),
                    ])
        if comandos:
            tabla.setStyle(TableStyle(comandos))

    elementos = []
    NEGRO = colors.HexColor("#111827")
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
                    ParagraphStyle("cab_titulo", fontName="Helvetica-Bold", fontSize=12, textColor=NEGRO, leading=14),
                ),
                Paragraph(
                    f"<font size=8 color='#475569'>Generado:<br/>{date.today().strftime('%d/%m/%Y')}</font>",
                    ParagraphStyle("cab_fecha", fontName="Helvetica", fontSize=8, alignment=2, textColor=colors.HexColor("#475569")),
                ),
            ],
            [
                Paragraph(
                    "NÓMINA OFICIAL Y CONTROL DE ASISTENCIA",
                    ParagraphStyle("cab_banda", fontName="Helvetica-Bold", fontSize=10, alignment=1, textColor=colors.white),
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
    elementos.append(cab_inst)
    elementos.append(Spacer(1, 0.25 * cm))
    elementos += caja_resumen([
        ("Materia",   f"{oferta['asignatura_codigo'] or ''} - {oferta['asignatura_nombre']}"),
        ("Carrera",   oferta["carrera_nombre"] or "—"),
        ("Docente",   oferta["docente_nombre"] or "Por asignar"),
        ("Semestre",  oferta["nivel_nombre"] or "—"),
        ("Grupo",     oferta["grupo_nombre"] or "—"),
        ("Turno",     oferta["turno_nombre"] or "—"),
        ("Horario",   horarios_str),
        ("Inscritos", f"{len(alumnos)} estudiantes"),
    ], pw)

    NUM_CASILLAS = 8
    cabecera_fila1 = ["#", "Cédula", "Código", "Nombres y Apellidos"] + [f"Clase {i+1}" for i in range(NUM_CASILLAS)] + ["Obs / %"]
    fechas_clase = [
        Paragraph(
            sesion["fecha_clase"].strftime("%d/%m/%Y") if sesion and sesion["fecha_clase"] else "",
            ParagraphStyle("fecha_clase_planilla", fontName="Helvetica-Bold", fontSize=5.8, leading=6.5, alignment=1),
        )
        for sesion in sesiones[:NUM_CASILLAS]
    ]
    fechas_clase.extend([""] * (NUM_CASILLAS - len(fechas_clase)))
    cabecera_fila2 = ["", "", "", "Fecha de clase:"] + fechas_clase + [""]

    filas = [cabecera_fila1, cabecera_fila2]
    bloque_inicial = sesiones[:NUM_CASILLAS]
    for r in alumnos:
        filas.append(fila_planilla(r, bloque_inicial))

    if not alumnos:
        filas.append(["—", "—", "—", "No existen estudiantes matriculados en esta asignatura todavía."] + ["" for _ in range(NUM_CASILLAS)] + [""])

    col_w = [0.8 * cm, 1.8 * cm, 1.8 * cm, 6.4 * cm] + [1.3 * cm for _ in range(NUM_CASILLAS)] + [5.5 * cm]

    tabla = Table(filas, colWidths=col_w, repeatRows=2)
    tabla.setStyle(TableStyle([
        ("FONTNAME",       (0, 0), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE",       (0, 0), (-1, -1), 7),
        ("FONTSIZE",       (4, 1), (3 + NUM_CASILLAS, 1), 5.8),
        ("BACKGROUND",     (0, 0), (-1, 0), NEGRO),
        ("TEXTCOLOR",      (0, 0), (-1, 0), colors.white),
        ("BACKGROUND",     (0, 1), (-1, 1), colors.HexColor("#F1F5F9")),
        ("TEXTCOLOR",      (0, 1), (-1, 1), NEGRO),
        ("ALIGN",          (0, 0), (2, -1), "CENTER"),
        ("ALIGN",          (4, 0), (-1, -1), "CENTER"),
        ("VALIGN",         (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 2), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("GRID",           (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("TOPPADDING",     (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING",  (0, 0), (-1, -1), 3),
        ("LEFTPADDING",    (0, 0), (-1, -1), 2),
        ("RIGHTPADDING",   (0, 0), (-1, -1), 2),
        ("MINROWHEIGHT",   (0, 2), (-1, -1), 0.65 * cm),
    ]))
    colorear_marcas(tabla, bloque_inicial)
    elementos.append(tabla)

    for inicio_sesiones in range(NUM_CASILLAS, len(sesiones), NUM_CASILLAS):
        elementos.append(PageBreak())
        elementos.extend(_cabecera_nomina(oferta, horarios_str, len(alumnos), pw))
        bloque = sesiones[inicio_sesiones:inicio_sesiones + NUM_CASILLAS]
        fechas_bloque = [
            Paragraph(
                sesion["fecha_clase"].strftime("%d/%m/%Y") if sesion["fecha_clase"] else "",
                ParagraphStyle("fecha_clase_planilla_extra", fontName="Helvetica-Bold", fontSize=5.8, leading=6.5, alignment=1),
            )
            for sesion in bloque
        ]
        fechas_bloque.extend([""] * (NUM_CASILLAS - len(fechas_bloque)))
        cabecera_bloque = [
            ["#", "Cédula", "Código", "Nombres y Apellidos"]
            + [f"Clase {inicio_sesiones + i + 1}" for i in range(NUM_CASILLAS)]
            + ["Obs / %"],
            ["", "", "", "Fecha de clase:"] + fechas_bloque + [""],
        ]
        filas_bloque = cabecera_bloque + [
            fila_planilla(alumno, bloque)
            for alumno in alumnos
        ]
        tabla_bloque = Table(
            filas_bloque,
            colWidths=[0.8 * cm, 1.8 * cm, 1.8 * cm, 6.4 * cm] + [1.3 * cm] * NUM_CASILLAS + [5.5 * cm],
            repeatRows=2,
        )
        tabla_bloque.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, 1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 7.5),
            ("FONTSIZE", (0, 1), (-1, 1), 6.5),
            ("FONTSIZE", (0, 2), (-1, -1), 7.5),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F1F5F9")),
            ("TEXTCOLOR", (0, 1), (-1, 1), colors.HexColor("#111827")),
            ("ALIGN", (0, 0), (2, -1), "CENTER"),
            ("ALIGN", (4, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ROWBACKGROUNDS", (0, 2), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ("MINROWHEIGHT", (0, 1), (-1, 1), 0.6 * cm),
            ("MINROWHEIGHT", (0, 2), (-1, -1), 0.65 * cm),
        ]))
        colorear_marcas(tabla_bloque, bloque)
        elementos.append(tabla_bloque)

    elementos.append(Spacer(1, 0.6 * cm))
    leyenda_firmas = Table([
        [
            Paragraph("<font size=7 color='#64748b'><b>Códigos de marcado:</b> [P] Presente &nbsp;|&nbsp; [F] Falta &nbsp;|&nbsp; [R] Retraso &nbsp;|&nbsp; [L] Licencia</font>", ParagraphStyle("leyenda", fontName="Helvetica", fontSize=7, textColor=colors.HexColor("#64748b"))),
            "",
            ""
        ],
        [Spacer(1, 0.4 * cm), "", ""],
        [
            "______________________________________",
            "",
            "______________________________________"
        ],
        [
            f"Firma del Docente: {oferta['docente_nombre'] or ''}",
            "",
            "Sello / V°B° Dirección Académica TECBA"
        ]
    ], colWidths=[9 * cm, 8.7 * cm, 9 * cm])
    leyenda_firmas.setStyle(TableStyle([
        ("ALIGN", (0, 2), (-1, -1), "CENTER"),
        ("FONTSIZE", (0, 2), (-1, -1), 7.5),
        ("FONTNAME", (0, 3), (-1, 3), "Helvetica-Bold"),
        ("TEXTCOLOR", (0, 3), (-1, 3), colors.HexColor("#334155")),
    ]))
    elementos.append(leyenda_firmas)

    doc.build(elementos)
    buffer.seek(0)
    return buffer.read()

