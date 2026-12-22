import csv
import io
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO

router = APIRouter()

NOTAS_ROLES = (ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO)


@router.get("")
def listar_notas_finales(
    q: Optional[str] = Query(default=None),
    gestion: Optional[str] = Query(default=None),
    estado: Optional[str] = Query(default=None),
    solo_sin_emparejar: bool = Query(default=False),
    emparejamiento: Optional[str] = Query(
        default=None,
        description="EMPAREJADOS | SIN_EMPAREJAR | SIN_ESTUDIANTE | SIN_ASIGNATURA",
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*NOTAS_ROLES)),
) -> dict:
    """Lista las notas finales cargadas con resumen de emparejamiento y filtros."""
    resumen_row = db.execute(
        text("""
            SELECT
                COUNT(*) AS total,
                COUNT(*) FILTER (WHERE estudiante_id IS NOT NULL AND asignatura_id IS NOT NULL) AS emparejadas,
                COUNT(*) FILTER (WHERE estudiante_id IS NULL) AS sin_estudiante,
                COUNT(*) FILTER (WHERE asignatura_id IS NULL) AS sin_asignatura,
                COUNT(*) FILTER (WHERE estado = 'APROBADO') AS aprobados,
                COUNT(*) FILTER (WHERE estado = 'REPROBADO') AS reprobados
            FROM sgetecba.notas_finales
            WHERE eliminado_en IS NULL
        """)
    ).mappings().first()

    where = ["nf.eliminado_en IS NULL"]
    params: dict = {}
    if q and q.strip():
        where.append("""(
            nf.ci_student ILIKE :q
            OR nf.cod_subject ILIKE :q
            OR COALESCE(e.nombre_completo, '') ILIKE :q
            OR COALESCE(a.nombre, '') ILIKE :q
        )""")
        params["q"] = f"%{q.strip()}%"
    if gestion and gestion.strip():
        where.append("nf.gestion = :gestion")
        params["gestion"] = gestion.strip()
    if estado and estado.strip():
        where.append("nf.estado = :estado")
        params["estado"] = estado.strip().upper()
    emp_mode = (emparejamiento or "").strip().upper()
    if emp_mode == "EMPAREJADOS":
        where.append("(nf.estudiante_id IS NOT NULL AND nf.asignatura_id IS NOT NULL)")
    elif emp_mode == "SIN_EMPAREJAR" or solo_sin_emparejar:
        where.append("(nf.estudiante_id IS NULL OR nf.asignatura_id IS NULL)")
    elif emp_mode == "SIN_ESTUDIANTE":
        where.append("nf.estudiante_id IS NULL")
    elif emp_mode == "SIN_ASIGNATURA":
        where.append("nf.asignatura_id IS NULL")

    where_sql = " AND ".join(where)
    total_filtrado = db.execute(
        text(f"""
            SELECT COUNT(*)
            FROM sgetecba.notas_finales nf
            LEFT JOIN sgetecba.estudiantes e ON e.id = nf.estudiante_id
            LEFT JOIN sgetecba.asignaturas a ON a.id = nf.asignatura_id
            WHERE {where_sql}
        """),
        params,
    ).scalar_one()

    rows = db.execute(
        text(f"""
            SELECT
                nf.id,
                nf.estudiante_id,
                COALESCE(e.nombre_completo, 'Sin emparejar') AS estudiante_nombre,
                nf.ci_student,
                nf.asignatura_id,
                COALESCE(a.nombre, 'Sin emparejar') AS asignatura_nombre,
                nf.cod_subject,
                nf.carrera_id,
                COALESCE(c.nombre, nf.cod_career, '—') AS carrera_nombre,
                nf.gestion,
                nf.periodo,
                nf.nota_final,
                nf.instancia,
                nf.estado,
                nf.origen
            FROM sgetecba.notas_finales nf
            LEFT JOIN sgetecba.estudiantes e ON e.id = nf.estudiante_id
            LEFT JOIN sgetecba.asignaturas a ON a.id = nf.asignatura_id
            LEFT JOIN sgetecba.carreras c ON c.id = nf.carrera_id
            WHERE {where_sql}
            ORDER BY nf.id DESC
            OFFSET :offset LIMIT :limit
        """),
        {**params, "offset": (page - 1) * page_size, "limit": page_size},
    ).mappings().all()

    return {
        "resumen": {
            "total": int(resumen_row["total"] or 0),
            "emparejadas": int(resumen_row["emparejadas"] or 0),
            "sin_estudiante": int(resumen_row["sin_estudiante"] or 0),
            "sin_asignatura": int(resumen_row["sin_asignatura"] or 0),
            "aprobados": int(resumen_row["aprobados"] or 0),
            "reprobados": int(resumen_row["reprobados"] or 0),
        },
        "items": [dict(r) for r in rows],
        "total": int(total_filtrado),
        "page": page,
        "page_size": page_size,
    }


@router.post("/importar")
async def importar_notas_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> dict:
    """Importa notas finales desde un archivo CSV (ci_student, cod_subject, nota_final, gestion, periodo)."""
    raw = await file.read()
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw.decode("latin-1", errors="ignore")

    reader = csv.DictReader(io.StringIO(content))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="El archivo CSV está vacío.")

    est_map = {
        (r[1] or "").strip(): int(r[0])
        for r in db.execute(text("SELECT id, cedula_identidad FROM sgetecba.estudiantes WHERE eliminado_en IS NULL AND cedula_identidad IS NOT NULL")).all()
    }
    asig_map = {
        (r[1] or "").strip().upper(): int(r[0])
        for r in db.execute(text("SELECT id, codigo FROM sgetecba.asignaturas WHERE eliminado_en IS NULL AND codigo IS NOT NULL")).all()
    }

    insertados = 0
    for row in reader:
        ci = (row.get("ci_student") or row.get("ci") or "").strip()
        cod = (row.get("cod_subject") or row.get("codigo_materia") or "").strip().upper()
        if not ci or not cod:
            continue
        try:
            nota = float(row.get("nota_final") or row.get("nota") or 0)
        except ValueError:
            nota = 0.0
        gestion = (row.get("gestion") or "").strip() or None
        periodo = (row.get("periodo") or "").strip() or None
        estado = "APROBADO" if nota >= 51 else "REPROBADO"

        res = db.execute(
            text("""
                INSERT INTO sgetecba.notas_finales
                    (estudiante_id, asignatura_id, ci_student, cod_subject, gestion, periodo, nota_final, estado, origen)
                VALUES
                    (:eid, :aid, :ci, :cod, :gestion, :periodo, :nota, :estado, 'CSV')
                ON CONFLICT DO NOTHING
            """),
            {
                "eid": est_map.get(ci),
                "aid": asig_map.get(cod),
                "ci": ci,
                "cod": cod,
                "gestion": gestion,
                "periodo": periodo,
                "nota": nota,
                "estado": estado,
            },
        )
        insertados += res.rowcount or 0

    db.commit()
    return {"insertados": insertados}


@router.delete("")
def limpiar_notas_finales(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> dict:
    """Elimina todas las notas finales cargadas en sgetecba.notas_finales."""
    res = db.execute(text("DELETE FROM sgetecba.notas_finales"))
    db.commit()
    return {"ok": True, "eliminados": res.rowcount or 0}
