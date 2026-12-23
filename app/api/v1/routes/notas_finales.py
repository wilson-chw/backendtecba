import csv
import io
import json
import logging
from typing import Iterator, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.deps import require_roles
from app.core.roles import ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO

logger = logging.getLogger(__name__)

router = APIRouter()

NOTAS_ROLES = (ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO)
LOTE_INSERT = 500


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


def _evento_ndjson(payload: dict) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def _parsear_notas_csv(raw: bytes) -> list[dict]:
    """Decodifica y valida el CSV, devolviendo las filas normalizadas."""
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw.decode("latin-1", errors="ignore")

    if not content.strip():
        raise HTTPException(status_code=400, detail="El archivo CSV está vacío.")

    primera_linea = content.splitlines()[0] if content.splitlines() else ""
    delimiter = ";" if primera_linea.count(";") > primera_linea.count(",") else ","

    reader = csv.DictReader(io.StringIO(content), delimiter=delimiter)
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="El archivo CSV no tiene encabezados.")

    reader.fieldnames = [
        (nombre or "").strip().lstrip("\ufeff").lower()
        for nombre in reader.fieldnames
    ]
    campos = set(reader.fieldnames)
    if not ({"ci_student", "ci", "cedula", "cedula_identidad"} & campos):
        raise HTTPException(
            status_code=400,
            detail="El CSV no contiene la columna de cédula (ci_student).",
        )
    if not ({"cod_subject", "codigo_materia", "codigo", "cod_asignatura"} & campos):
        raise HTTPException(
            status_code=400,
            detail="El CSV no contiene la columna de código de asignatura (cod_subject).",
        )
    if not ({"nota_final", "nota"} & campos):
        raise HTTPException(
            status_code=400,
            detail="El CSV no contiene la columna de nota (nota_final).",
        )

    filas: list[dict] = []
    for row in reader:
        ci = (row.get("ci_student") or row.get("ci") or row.get("cedula") or row.get("cedula_identidad") or "").strip()
        cod = (row.get("cod_subject") or row.get("codigo_materia") or row.get("codigo") or row.get("cod_asignatura") or "").strip().upper()
        if not ci or not cod:
            continue
        texto_nota = (row.get("nota_final") or row.get("nota") or "").strip().replace(",", ".")
        try:
            nota = float(texto_nota) if texto_nota else 0.0
        except ValueError:
            nota = 0.0
        gestion = (row.get("gestion") or "").strip() or None
        periodo = (row.get("periodo") or "").strip() or None
        filas.append({
            "ci": ci,
            "cod": cod,
            "nota": nota,
            "gestion": gestion,
            "periodo": periodo,
            "estado": "APROBADO" if nota >= 51 else "REPROBADO",
        })

    if not filas:
        raise HTTPException(status_code=400, detail="El CSV no contiene filas válidas para importar.")
    return filas


def _stream_importacion(filas: list[dict]) -> Iterator[bytes]:
    """Inserta las notas por lotes y emite el avance fila por fila (NDJSON)."""
    db = SessionLocal()
    try:
        est_map = {
            (r[1] or "").strip(): (int(r[0]), (r[2] or "").strip())
            for r in db.execute(text(
                "SELECT id, cedula_identidad, nombre_completo FROM sgetecba.estudiantes "
                "WHERE eliminado_en IS NULL AND cedula_identidad IS NOT NULL"
            )).all()
        }
        asig_map = {
            (r[1] or "").strip().upper(): int(r[0])
            for r in db.execute(text(
                "SELECT id, codigo FROM sgetecba.asignaturas "
                "WHERE eliminado_en IS NULL AND codigo IS NOT NULL"
            )).all()
        }

        total = len(filas)
        yield _evento_ndjson({"type": "start", "total": total})

        insertados = 0
        for inicio in range(0, total, LOTE_INSERT):
            lote = filas[inicio:inicio + LOTE_INSERT]
            placeholders: list[str] = []
            params: dict = {}
            for j, fila in enumerate(lote):
                est = est_map.get(fila["ci"])
                asig_id = asig_map.get(fila["cod"])
                fila["eid"] = est[0] if est else None
                fila["nombre"] = est[1] if est else ""
                fila["aid"] = asig_id
                placeholders.append(
                    f"(:est{j}, :asig{j}, :ci{j}, :cod{j}, :ges{j}, :per{j}, :nota{j}, :estado{j}, 'CSV')"
                )
                params[f"est{j}"] = fila["eid"]
                params[f"asig{j}"] = asig_id
                params[f"ci{j}"] = fila["ci"]
                params[f"cod{j}"] = fila["cod"]
                params[f"ges{j}"] = fila["gestion"]
                params[f"per{j}"] = fila["periodo"]
                params[f"nota{j}"] = fila["nota"]
                params[f"estado{j}"] = fila["estado"]

            res = db.execute(
                text(
                    "INSERT INTO sgetecba.notas_finales "
                    "(estudiante_id, asignatura_id, ci_student, cod_subject, gestion, periodo, nota_final, estado, origen) "
                    "VALUES " + ", ".join(placeholders) + " ON CONFLICT DO NOTHING"
                ),
                params,
            )
            insertados += res.rowcount or 0

            for k, fila in enumerate(lote, start=inicio + 1):
                yield _evento_ndjson({
                    "type": "progress",
                    "processed": k,
                    "total": total,
                    "insertados": insertados,
                    "ci": fila["ci"],
                    "estudiante": fila["nombre"],
                    "encontrado": fila["eid"] is not None,
                    "asignatura": fila["cod"],
                    "asignatura_encontrada": fila["aid"] is not None,
                    "nota": fila["nota"],
                    "gestion": fila["gestion"] or "",
                })

        db.commit()
        yield _evento_ndjson({
            "type": "done",
            "total": total,
            "insertados": insertados,
            "duplicados": total - insertados,
        })
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.exception("Error al importar notas CSV")
        yield _evento_ndjson({
            "type": "error",
            "message": f"Error al procesar el archivo: {exc}",
        })
    finally:
        db.close()


@router.post("/importar")
async def importar_notas_csv(
    file: UploadFile = File(...),
    _: dict = Depends(require_roles(*NOTAS_ROLES)),
) -> StreamingResponse:
    """Importa notas finales desde un CSV y transmite el avance en tiempo real (NDJSON)."""
    raw = await file.read()
    filas = _parsear_notas_csv(raw)
    return StreamingResponse(
        _stream_importacion(filas),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete("")
def limpiar_notas_finales(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> dict:
    """Elimina todas las notas finales cargadas en sgetecba.notas_finales."""
    res = db.execute(text("DELETE FROM sgetecba.notas_finales"))
    db.commit()
    return {"ok": True, "eliminados": res.rowcount or 0}
