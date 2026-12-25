import csv
import io
import json
import logging
from typing import Callable, Iterator, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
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

CAMPOS_CI = ("ci_student", "ci", "cedula", "cedula_identidad")
CAMPOS_COD = ("cod_subject", "codigo_materia", "codigo", "cod_asignatura")
CAMPOS_NOTA = ("nota_final", "nota", "score_kinterno")
CAMPOS_ESTADO = ("status_kinterno", "estado_kinterno", "estado")
CAMPOS_GESTION = ("year_kinterno", "gestion")
CAMPOS_PERIODO = ("periodo",)
CAMPOS_DETALLE_EXCEL = (
    "name_student",
    "first_student",
    "second_student",
    "id_kinterno",
    "cod_student",
    "codprog_student",
    "status_kinterno",
)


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
                COUNT(*) FILTER (WHERE estado = 'REPROBADO') AS reprobados,
                COUNT(*) FILTER (WHERE estado = 'ABANDONO') AS abandonos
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
            OR COALESCE(nf.detalle_json->>'nombre_estudiante', '') ILIKE :q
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
                COALESCE(
                    e.nombre_completo,
                    NULLIF(BTRIM(nf.detalle_json->>'nombre_estudiante'), ''),
                    'Sin emparejar'
                ) AS estudiante_nombre,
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
            "abandonos": int(resumen_row["abandonos"] or 0),
        },
        "items": [dict(r) for r in rows],
        "total": int(total_filtrado),
        "page": page,
        "page_size": page_size,
    }


def _evento_ndjson(payload: dict) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def _texto_celda(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def _normalizar_nota(valor: object) -> float:
    texto = _texto_celda(valor).replace(",", ".")
    try:
        return float(texto) if texto else 0.0
    except ValueError:
        return 0.0


def _normalizar_estado(valor: str, nota: float) -> str:
    estado = (valor or "").strip().upper()
    if estado in {"APROBADO", "REPROBADO", "ABANDONO"}:
        return estado
    if "APROB" in estado:
        return "APROBADO"
    if "ABAND" in estado or "RETIR" in estado:
        return "ABANDONO"
    if "REPROB" in estado:
        return "REPROBADO"
    return "APROBADO" if nota >= 51 else "REPROBADO"


def _validar_cabeceras(campos: set[str]) -> None:
    if not (set(CAMPOS_CI) & campos):
        raise HTTPException(
            status_code=400,
            detail="El archivo no contiene la columna de cédula (ci_student).",
        )
    if not (set(CAMPOS_COD) & campos):
        raise HTTPException(
            status_code=400,
            detail="El archivo no contiene la columna de código de asignatura (cod_subject).",
        )
    if not (set(CAMPOS_NOTA) & campos):
        raise HTTPException(
            status_code=400,
            detail="El archivo no contiene la columna de nota (nota_final / score_kinterno).",
        )


def _armar_fila(obtener: Callable[[tuple[str, ...]], object]) -> dict | None:
    ci = _texto_celda(obtener(CAMPOS_CI))
    cod = _texto_celda(obtener(CAMPOS_COD)).upper()
    if not ci or not cod:
        return None
    nota = _normalizar_nota(obtener(CAMPOS_NOTA))
    return {
        "ci": ci,
        "cod": cod,
        "nota": nota,
        "gestion": _texto_celda(obtener(CAMPOS_GESTION)) or None,
        "periodo": _texto_celda(obtener(CAMPOS_PERIODO)) or None,
        "estado": _normalizar_estado(_texto_celda(obtener(CAMPOS_ESTADO)), nota),
        "nombre_excel": "",
        "detalle": None,
    }


def _completar_detalle_excel(fila: dict, valores: dict[str, object]) -> None:
    nombre_excel = " ".join(
        parte
        for parte in (
            _texto_celda(valores.get("name_student")),
            _texto_celda(valores.get("first_student")),
            _texto_celda(valores.get("second_student")),
        )
        if parte
    ).strip()

    detalle: dict[str, object] = {}
    for clave in ("id_kinterno", "cod_student", "codprog_student"):
        valor = _texto_celda(valores.get(clave))
        if valor:
            detalle[clave] = valor

    status = _texto_celda(valores.get("status_kinterno"))
    if status:
        detalle["status_kinterno"] = status.upper()

    if nombre_excel:
        detalle["nombre_estudiante"] = nombre_excel
        fila["nombre_excel"] = nombre_excel

    if detalle:
        fila["detalle"] = json.dumps(detalle, ensure_ascii=False)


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
    campos = {nombre for nombre in reader.fieldnames if nombre}
    _validar_cabeceras(campos)

    filas: list[dict] = []
    for row in reader:
        def obtener(candidatos: tuple[str, ...], _row: dict = row) -> object:
            for candidato in candidatos:
                valor = _row.get(candidato)
                if valor is not None and str(valor).strip() != "":
                    return valor
            return None

        fila = _armar_fila(obtener)
        if not fila:
            continue
        _completar_detalle_excel(
            fila,
            {clave: row.get(clave) for clave in CAMPOS_DETALLE_EXCEL},
        )
        filas.append(fila)

    if not filas:
        raise HTTPException(status_code=400, detail="El archivo CSV no contiene filas válidas para importar.")
    return filas


def _parsear_notas_xlsx(raw: bytes) -> list[dict]:
    """Decodifica y valida un Excel (.xlsx/.xlsm), incluyendo el formato kinterno."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400,
            detail="No se pudo leer el archivo Excel. Verifica que sea un .xlsx válido.",
        ) from exc

    try:
        ws = wb.active
        if ws is None:
            raise HTTPException(status_code=400, detail="El archivo Excel no tiene hojas.")
        rows = ws.iter_rows(values_only=True)
        try:
            cabecera = next(rows)
        except StopIteration as exc:
            raise HTTPException(status_code=400, detail="El archivo Excel está vacío.") from exc

        nombres = [_texto_celda(celda).lstrip("\ufeff").lower() for celda in cabecera]
        idx = {nombre: i for i, nombre in enumerate(nombres) if nombre}
        _validar_cabeceras(set(idx))

        filas: list[dict] = []
        for row in rows:
            if not row or all(_texto_celda(valor) == "" for valor in row):
                continue

            def valor_columna(nombre: str, _row: tuple = row) -> object:
                i = idx.get(nombre)
                if i is None or i >= len(_row):
                    return None
                return _row[i]

            def obtener(candidatos: tuple[str, ...], _valor=valor_columna) -> object:
                for candidato in candidatos:
                    valor = _valor(candidato)
                    if valor is not None and _texto_celda(valor) != "":
                        return valor
                return None

            fila = _armar_fila(obtener)
            if not fila:
                continue
            _completar_detalle_excel(
                fila,
                {clave: valor_columna(clave) for clave in CAMPOS_DETALLE_EXCEL},
            )
            filas.append(fila)
    finally:
        wb.close()

    if not filas:
        raise HTTPException(
            status_code=400,
            detail="El archivo Excel no contiene filas válidas para importar.",
        )
    return filas


def _parsear_notas_archivo(raw: bytes, extension: str) -> tuple[list[dict], str]:
    if extension in {"xlsx", "xlsm"}:
        return _parsear_notas_xlsx(raw), "XLSX"
    return _parsear_notas_csv(raw), "CSV"


def _stream_importacion(filas: list[dict], origen: str) -> Iterator[bytes]:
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
            params: dict = {"origen": origen}
            for j, fila in enumerate(lote):
                est = est_map.get(fila["ci"])
                asig_id = asig_map.get(fila["cod"])
                fila["eid"] = est[0] if est else None
                fila["nombre"] = est[1] if est else ""
                fila["aid"] = asig_id
                placeholders.append(
                    f"(:est{j}, :asig{j}, :ci{j}, :cod{j}, :ges{j}, :per{j}, :nota{j}, :estado{j}, :origen, CAST(:det{j} AS jsonb))"
                )
                params[f"est{j}"] = fila["eid"]
                params[f"asig{j}"] = asig_id
                params[f"ci{j}"] = fila["ci"]
                params[f"cod{j}"] = fila["cod"]
                params[f"ges{j}"] = fila["gestion"]
                params[f"per{j}"] = fila["periodo"]
                params[f"nota{j}"] = fila["nota"]
                params[f"estado{j}"] = fila["estado"]
                params[f"det{j}"] = fila.get("detalle")

            res = db.execute(
                text(
                    "INSERT INTO sgetecba.notas_finales "
                    "(estudiante_id, asignatura_id, ci_student, cod_subject, gestion, periodo, nota_final, estado, origen, detalle_json) "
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
                    "estudiante": fila["nombre"] or fila.get("nombre_excel") or "",
                    "encontrado": fila["eid"] is not None,
                    "asignatura": fila["cod"],
                    "asignatura_encontrada": fila["aid"] is not None,
                    "nota": fila["nota"],
                    "gestion": fila["gestion"] or "",
                    "estado": fila["estado"],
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
        logger.exception("Error al importar notas")
        yield _evento_ndjson({
            "type": "error",
            "message": f"Error al procesar el archivo: {exc}",
        })
    finally:
        db.close()


@router.post("/importar")
async def importar_notas(
    file: UploadFile = File(...),
    _: dict = Depends(require_roles(*NOTAS_ROLES)),
) -> StreamingResponse:
    """Importa notas finales desde CSV o Excel y transmite el avance en tiempo real (NDJSON)."""
    filename = file.filename or ""
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension == "xls":
        raise HTTPException(
            status_code=400,
            detail="El formato .xls no está soportado. Guarda el archivo como .xlsx o CSV.",
        )
    if extension not in {"csv", "xlsx", "xlsm"}:
        raise HTTPException(
            status_code=400,
            detail="Archivo no permitido. Se aceptan .csv, .xlsx o .xlsm.",
        )
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")
    filas, origen = await run_in_threadpool(_parsear_notas_archivo, raw, extension)
    return StreamingResponse(
        _stream_importacion(filas, origen),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


def _leer_estudiantes_excel(file: UploadFile) -> list[dict]:
    from app.services.estudiantes_kinterno import parsear_estudiantes_kinterno
    filename = file.filename or ""
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension == "xls":
        raise HTTPException(
            status_code=400,
            detail="El formato .xls no está soportado. Guarda el archivo como .xlsx.",
        )
    if extension not in {"xlsx", "xlsm"}:
        raise HTTPException(
            status_code=400,
            detail="Para registrar estudiantes usa el Excel kinterno (.xlsx o .xlsm).",
        )
    raw = file.file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")
    try:
        return parsear_estudiantes_kinterno(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/estudiantes/preview")
def preview_estudiantes_kinterno(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*NOTAS_ROLES)),
) -> dict:
    """Informa cuántos estudiantes del Excel kinterno aún no están registrados."""
    from app.services.estudiantes_kinterno import previsualizar_estudiantes_kinterno
    estudiantes = _leer_estudiantes_excel(file)
    return previsualizar_estudiantes_kinterno(db, estudiantes)


@router.post("/estudiantes/registrar")
def registrar_estudiantes_desde_kinterno(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*NOTAS_ROLES)),
) -> dict:
    """Registra en bloque los estudiantes del Excel y vincula sus notas históricas."""
    from app.services.estudiantes_kinterno import registrar_estudiantes_kinterno
    estudiantes = _leer_estudiantes_excel(file)
    try:
        return registrar_estudiantes_kinterno(
            db,
            estudiantes,
            usuario_id=current_user.get("user_id"),
        )
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.exception("Error al registrar estudiantes desde kinterno")
        raise HTTPException(
            status_code=500,
            detail=f"No se pudieron registrar los estudiantes: {exc}",
        ) from exc


@router.delete("")
def limpiar_notas_finales(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> dict:
    """Elimina todas las notas finales cargadas en sgetecba.notas_finales."""
    res = db.execute(text("DELETE FROM sgetecba.notas_finales"))
    db.commit()
    return {"ok": True, "eliminados": res.rowcount or 0}
