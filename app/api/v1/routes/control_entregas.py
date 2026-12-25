import io
from datetime import date, datetime
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, DOCENTE_ONLY_ROLES, ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO

router = APIRouter()

_ROLES_GESTION = (ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO)


def _ensure_table(db: Session) -> None:
    db.execute(text("""
        CREATE TABLE IF NOT EXISTS sgetecba.plazos_entrega_docente (
            id SERIAL PRIMARY KEY,
            tipo VARCHAR(20) NOT NULL CHECK (tipo IN ('ASISTENCIA', 'NOTAS')),
            periodo_academico_id INT NULL,
            titulo VARCHAR(180) NOT NULL,
            fecha_inicio DATE NOT NULL,
            hora_inicio VARCHAR(10) NOT NULL DEFAULT '00:00',
            fecha_fin DATE NOT NULL,
            hora_fin VARCHAR(10) NOT NULL DEFAULT '23:59',
            descripcion TEXT NULL,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            creado_por INT NULL,
            creado_en TIMESTAMP NOT NULL DEFAULT NOW()
        )
    """))
    db.execute(text("ALTER TABLE sgetecba.plazos_entrega_docente ADD COLUMN IF NOT EXISTS hora_inicio VARCHAR(10) NOT NULL DEFAULT '00:00'"))
    db.execute(text("ALTER TABLE sgetecba.plazos_entrega_docente ADD COLUMN IF NOT EXISTS hora_fin VARCHAR(10) NOT NULL DEFAULT '23:59'"))
    db.commit()


class PlazoEntregaCreate(BaseModel):
    tipo: str
    periodo_academico_id: Optional[int] = None
    titulo: str
    fecha_inicio: date
    hora_inicio: str = "00:00"
    fecha_fin: date
    hora_fin: str = "23:59"
    descripcion: Optional[str] = None


@router.get("/plazos")
def listar_plazos(
    tipo: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES, *DOCENTE_ONLY_ROLES)),
):
    _ensure_table(db)
    where = "WHERE p.activo = TRUE"
    params: dict = {}
    if tipo and tipo.upper() in ("ASISTENCIA", "NOTAS"):
        where += " AND p.tipo = :tipo"
        params["tipo"] = tipo.upper()

    rows = db.execute(
        text(f"""
            SELECT p.id, p.tipo, p.periodo_academico_id,
                   COALESCE(pa.nombre, 'Todos los períodos') AS periodo_nombre,
                   p.titulo, p.fecha_inicio, COALESCE(p.hora_inicio, '00:00') AS hora_inicio,
                   p.fecha_fin, COALESCE(p.hora_fin, '23:59') AS hora_fin,
                   p.descripcion, p.creado_en
            FROM sgetecba.plazos_entrega_docente p
            LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = p.periodo_academico_id
            {where}
            ORDER BY p.creado_en DESC, p.id DESC
        """),
        params,
    ).mappings().all()
    return [dict(r) for r in rows]


@router.post("/plazos", status_code=status.HTTP_201_CREATED)
def crear_plazo(
    payload: PlazoEntregaCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*_ROLES_GESTION)),
):
    _ensure_table(db)
    tipo_norm = payload.tipo.strip().upper()
    if tipo_norm not in ("ASISTENCIA", "NOTAS"):
        raise HTTPException(status_code=422, detail="El tipo debe ser ASISTENCIA o NOTAS.")
    if payload.fecha_fin < payload.fecha_inicio:
        raise HTTPException(status_code=422, detail="La fecha final no puede ser menor que la fecha de inicio.")

    row = db.execute(
        text("""
            INSERT INTO sgetecba.plazos_entrega_docente
                (tipo, periodo_academico_id, titulo, fecha_inicio, hora_inicio, fecha_fin, hora_fin, descripcion, creado_por)
            VALUES
                (:tipo, :pid, :titulo, :fi, :hi, :ff, :hf, :desc, :uid)
            RETURNING id, tipo, periodo_academico_id, titulo, fecha_inicio, hora_inicio, fecha_fin, hora_fin, descripcion, creado_en
        """),
        {
            "tipo": tipo_norm,
            "pid": payload.periodo_academico_id,
            "titulo": payload.titulo.strip(),
            "fi": payload.fecha_inicio,
            "hi": (payload.hora_inicio or "00:00").strip(),
            "ff": payload.fecha_fin,
            "hf": (payload.hora_fin or "23:59").strip(),
            "desc": payload.descripcion.strip() if payload.descripcion else None,
            "uid": current_user.get("user_id"),
        },
    ).mappings().first()
    db.commit()
    return dict(row)


@router.delete("/plazos/{plazo_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_plazo(
    plazo_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_GESTION)),
):
    _ensure_table(db)
    db.execute(
        text("UPDATE sgetecba.plazos_entrega_docente SET activo = FALSE WHERE id = :id"),
        {"id": plazo_id},
    )
    db.commit()


def _consultar_cumplimiento(
    db: Session,
    tipo: str,
    plazo_id: Optional[int],
    periodo_academico_id: Optional[int],
    carrera_id: Optional[int],
    estado_entrega: Optional[str],
    q: Optional[str],
) -> tuple[dict | None, list[dict]]:
    _ensure_table(db)
    tipo_norm = tipo.upper() if tipo.upper() in ("ASISTENCIA", "NOTAS") else "ASISTENCIA"

    plazo = None
    if plazo_id:
        plazo = db.execute(
            text("SELECT * FROM sgetecba.plazos_entrega_docente WHERE id = :id AND activo = TRUE"),
            {"id": plazo_id},
        ).mappings().first()
    else:
        plazo = db.execute(
            text("""
                SELECT * FROM sgetecba.plazos_entrega_docente
                WHERE tipo = :tipo AND activo = TRUE
                ORDER BY creado_en DESC LIMIT 1
            """),
            {"tipo": tipo_norm},
        ).mappings().first()

    pid_filtro = periodo_academico_id
    fi = plazo["fecha_inicio"] if plazo else date.today()
    hi = (plazo.get("hora_inicio") if plazo else None) or "00:00"
    ff = plazo["fecha_fin"] if plazo else date.today()
    hf = (plazo.get("hora_fin") if plazo else None) or "23:59"

    filtros = ["ad.eliminado_en IS NULL", "oa.eliminado_en IS NULL", "d.eliminado_en IS NULL"]
    params: dict = {}
    if pid_filtro:
        filtros.append("oa.periodo_academico_id = :pid")
        params["pid"] = pid_filtro
    if carrera_id:
        filtros.append("oa.carrera_id = :cid")
        params["cid"] = carrera_id
    if q and q.strip():
        filtros.append("(LOWER(CONCAT(COALESCE(d.nombres, ''), ' ', COALESCE(d.apellidos, ''))) LIKE LOWER(:q) OR LOWER(a.nombre) LIKE LOWER(:q))")
        params["q"] = f"%{q.strip()}%"

    where = " AND ".join(filtros)

    if tipo_norm == "ASISTENCIA":
        sql = f"""
            SELECT
                ad.id AS asignacion_id,
                d.id AS docente_id,
                TRIM(CONCAT(COALESCE(d.nombres, ''), ' ', COALESCE(d.apellidos, ''))) AS docente_nombre,
                c.nombre AS carrera_nombre,
                a.nombre AS asignatura_nombre,
                COALESCE(pa.nombre, '—') AS periodo_nombre,
                MAX(COALESCE(sa.actualizado_en, sa.creado_en, sa.fecha_clase::timestamp)) AS fecha_entrega,
                COUNT(sa.id) AS total_registros
            FROM sgetecba.asignaciones_docente ad
            JOIN sgetecba.docentes d ON d.id = ad.docente_id
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = ad.oferta_asignatura_id
            JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
            LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
            LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
            LEFT JOIN sgetecba.sesiones_asistencia sa
                ON sa.oferta_asignatura_id = oa.id
               AND sa.eliminado_en IS NULL
               AND sa.estado_sesion != 'CANCELADA'
            WHERE {where}
            GROUP BY ad.id, d.id, d.nombres, d.apellidos, c.nombre, a.nombre, pa.nombre
            ORDER BY d.nombres ASC, d.apellidos ASC, a.nombre ASC
        """
    else:
        sql = f"""
            SELECT
                ad.id AS asignacion_id,
                d.id AS docente_id,
                TRIM(CONCAT(COALESCE(d.nombres, ''), ' ', COALESCE(d.apellidos, ''))) AS docente_nombre,
                c.nombre AS carrera_nombre,
                a.nombre AS asignatura_nombre,
                COALESCE(pa.nombre, '—') AS periodo_nombre,
                MAX(COALESCE(cal.actualizado_en, cal.creado_en)) AS fecha_entrega,
                COUNT(cal.id) AS total_registros
            FROM sgetecba.asignaciones_docente ad
            JOIN sgetecba.docentes d ON d.id = ad.docente_id
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = ad.oferta_asignatura_id
            JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
            LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
            LEFT JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
            LEFT JOIN sgetecba.inscripciones i ON i.oferta_asignatura_id = oa.id AND i.eliminado_en IS NULL
            LEFT JOIN sgetecba.calificaciones cal ON cal.inscripcion_id = i.id AND cal.eliminado_en IS NULL
            WHERE {where}
            GROUP BY ad.id, d.id, d.nombres, d.apellidos, c.nombre, a.nombre, pa.nombre
            ORDER BY d.nombres ASC, d.apellidos ASC, a.nombre ASC
        """

    rows = db.execute(text(sql), params).mappings().all()
    items: list[dict] = []
    for r in rows:
        f_ent_raw = r["fecha_entrega"]
        hora_ent = None
        if isinstance(f_ent_raw, datetime):
            hora_ent = f_ent_raw.strftime("%H:%M")
            f_ent = f_ent_raw.date()
        else:
            f_ent = f_ent_raw

        if f_ent is None or int(r["total_registros"] or 0) == 0:
            estado = "NO_SUBIO"
        elif f_ent <= ff:
            estado = "A_TIEMPO"
        else:
            estado = "RETRASADO"

        if estado_entrega and estado_entrega != "TODOS" and estado != estado_entrega:
            continue

        items.append({
            "asignacion_id": r["asignacion_id"],
            "docente_id": r["docente_id"],
            "docente_nombre": r["docente_nombre"],
            "carrera_nombre": r["carrera_nombre"] or "—",
            "asignatura_nombre": r["asignatura_nombre"],
            "periodo_nombre": r["periodo_nombre"],
            "fecha_entrega": f_ent.isoformat() if f_ent else None,
            "hora_entrega": hora_ent,
            "total_registros": int(r["total_registros"] or 0),
            "estado_entrega": estado,
            "fecha_inicio_plazo": fi.isoformat() if fi else None,
            "hora_inicio_plazo": hi,
            "fecha_fin_plazo": ff.isoformat() if ff else None,
            "hora_fin_plazo": hf,
        })

    return (dict(plazo) if plazo else None), items


@router.get("/cumplimiento")
def reporte_cumplimiento(
    tipo: str = Query("ASISTENCIA"),
    plazo_id: Optional[int] = Query(None),
    periodo_academico_id: Optional[int] = Query(None),
    carrera_id: Optional[int] = Query(None),
    estado_entrega: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
):
    plazo, items = _consultar_cumplimiento(db, tipo, plazo_id, periodo_academico_id, carrera_id, estado_entrega, q)
    return {"plazo": plazo, "items": items}


@router.get("/cumplimiento/pdf")
def reporte_cumplimiento_pdf(
    tipo: str = Query("ASISTENCIA"),
    plazo_id: Optional[int] = Query(None),
    periodo_academico_id: Optional[int] = Query(None),
    carrera_id: Optional[int] = Query(None),
    estado_entrega: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    plazo, items = _consultar_cumplimiento(db, tipo, plazo_id, periodo_academico_id, carrera_id, estado_entrega, q)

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
    NEGRO = colors.HexColor("#111827")

    logo_path = Path(__file__).resolve().parents[5] / "fronttecba" / "src" / "img" / "LogoTecbaPdf.png"
    logo_flowable: object = ""
    if logo_path.exists():
        logo_flowable = Image(str(logo_path), width=3.2 * cm, height=1.1 * cm, kind="proportional")

    titulo_doc = f"CONTROL DE ENTREGA DE {'ASISTENCIA' if tipo.upper() == 'ASISTENCIA' else 'NOTAS'}"
    cab = Table(
        [
            [
                logo_flowable,
                Paragraph(
                    f"<b>SGETECBA</b><br/><font size=8 color='#475569'>{titulo_doc}</font>",
                    ParagraphStyle("ct", fontName="Helvetica-Bold", fontSize=12, textColor=NEGRO, leading=14),
                ),
                Paragraph(
                    f"<font size=8 color='#475569'>Generado:<br/>{date.today().strftime('%d/%m/%Y')}</font>",
                    ParagraphStyle("cf", fontName="Helvetica", fontSize=8, alignment=2, textColor=colors.HexColor("#475569")),
                ),
            ]
        ],
        colWidths=[3.6 * cm, pw - 6.6 * cm, 3.0 * cm],
    )
    cab.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 1.0, NEGRO),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))

    elementos = [cab, Spacer(1, 0.3 * cm)]

    etiqueta_estado = {"A_TIEMPO": "A Tiempo", "RETRASADO": "Retrasado", "NO_SUBIO": "No Subió"}
    conteos = {
        "A_TIEMPO": sum(1 for it in items if it["estado_entrega"] == "A_TIEMPO"),
        "RETRASADO": sum(1 for it in items if it["estado_entrega"] == "RETRASADO"),
        "NO_SUBIO": sum(1 for it in items if it["estado_entrega"] == "NO_SUBIO"),
    }
    tarjetas = Table(
        [[
            Paragraph(f"<b>A TIEMPO</b><br/><font size='16'>{conteos['A_TIEMPO']}</font>", ParagraphStyle("kpi_tiempo", fontName="Helvetica", fontSize=8, leading=13, textColor=colors.HexColor("#047857"))),
            Paragraph(f"<b>RETRASADOS</b><br/><font size='16'>{conteos['RETRASADO']}</font>", ParagraphStyle("kpi_retraso", fontName="Helvetica", fontSize=8, leading=13, textColor=colors.HexColor("#b45309"))),
            Paragraph(f"<b>NO SUBIERON</b><br/><font size='16'>{conteos['NO_SUBIO']}</font>", ParagraphStyle("kpi_no_subio", fontName="Helvetica", fontSize=8, leading=13, textColor=colors.HexColor("#be123c"))),
        ]],
        colWidths=[pw / 3] * 3,
    )
    tarjetas.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#ecfdf5")),
        ("BACKGROUND", (1, 0), (1, 0), colors.HexColor("#fffbeb")),
        ("BACKGROUND", (2, 0), (2, 0), colors.HexColor("#fff1f2")),
        ("BOX", (0, 0), (0, 0), 0.6, colors.HexColor("#a7f3d0")),
        ("BOX", (1, 0), (1, 0), 0.6, colors.HexColor("#fde68a")),
        ("BOX", (2, 0), (2, 0), 0.6, colors.HexColor("#fecdd3")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    elementos.extend([tarjetas, Spacer(1, 0.25 * cm)])

    body_style = ParagraphStyle(
        "cumplimiento_body", fontName="Helvetica", fontSize=7.5,
        leading=9, textColor=NEGRO, wordWrap="CJK",
    )

    def formatear_fecha_hora(fecha_valor, hora_valor) -> str:
        if isinstance(fecha_valor, datetime):
            fecha_txt = fecha_valor.strftime("%d/%m/%Y")
            hora_txt = fecha_valor.strftime("%H:%M")
        elif isinstance(fecha_valor, date):
            fecha_txt = fecha_valor.strftime("%d/%m/%Y")
            hora_txt = str(hora_valor or "—")[:5]
        elif fecha_valor:
            try:
                fecha_txt = date.fromisoformat(str(fecha_valor)[:10]).strftime("%d/%m/%Y")
            except ValueError:
                fecha_txt = str(fecha_valor)
            hora_txt = str(hora_valor or "—")[:5]
        else:
            return "—"
        return f"{fecha_txt} {hora_txt}"

    plazo_info = plazo or (items[0] if items else {})
    fecha_inicio_plazo = formatear_fecha_hora(
        plazo_info.get("fecha_inicio", plazo_info.get("fecha_inicio_plazo")),
        plazo_info.get("hora_inicio", plazo_info.get("hora_inicio_plazo")),
    )
    fecha_fin_plazo = formatear_fecha_hora(
        plazo_info.get("fecha_fin", plazo_info.get("fecha_fin_plazo")),
        plazo_info.get("hora_fin", plazo_info.get("hora_fin_plazo")),
    )
    rango_plazo = f"{fecha_inicio_plazo} — {fecha_fin_plazo}"
    elementos.append(Spacer(1, 0.2 * cm))

    status_styles = {
        "A_TIEMPO": ParagraphStyle("estado_tiempo", parent=body_style, textColor=colors.HexColor("#047857"), alignment=1),
        "RETRASADO": ParagraphStyle("estado_retrasado", parent=body_style, textColor=colors.HexColor("#b45309"), alignment=1),
        "NO_SUBIO": ParagraphStyle("estado_no_subio", parent=body_style, textColor=colors.HexColor("#be123c"), alignment=1),
    }
    filas = [["#", "Docente", "Carrera", "Asignatura", "Período", "Fecha entrega", "Plazo (Inicio - Fin)", "Estado"]]
    for idx, it in enumerate(items, 1):
        filas.append([
            str(idx),
            Paragraph(escape(str(it["docente_nombre"] or "—")), body_style),
            Paragraph(escape(str(it["carrera_nombre"] or "—")), body_style),
            Paragraph(escape(str(it["asignatura_nombre"] or "—")), body_style),
            Paragraph(escape(str(it["periodo_nombre"] or "—")), body_style),
            Paragraph(escape(formatear_fecha_hora(it.get("fecha_entrega"), it.get("hora_entrega"))), body_style),
            Paragraph(escape(rango_plazo), body_style),
            Paragraph(escape(etiqueta_estado.get(it["estado_entrega"], it["estado_entrega"])), status_styles.get(it["estado_entrega"], body_style)),
        ])
    if not items:
        filas.append(["—", Paragraph("Sin registros para los filtros seleccionados.", body_style), "", "", "", "", "", ""])

    col_w = [0.9 * cm, 4.0 * cm, 3.7 * cm, 6.4 * cm, 3.4 * cm, 3.0 * cm, 3.8 * cm, 2.1 * cm]
    tabla = Table(filas, colWidths=col_w, repeatRows=1)
    tabla.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("FONTSIZE", (0, 1), (0, -1), 7.5),
        ("ALIGN", (0, 1), (0, -1), "CENTER"),
        ("BACKGROUND", (0, 0), (-1, 0), NEGRO),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))
    elementos.append(tabla)
    doc.build(elementos)

    return Response(
        content=buffer.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename=control_entregas_{tipo.lower()}.pdf"},
    )
