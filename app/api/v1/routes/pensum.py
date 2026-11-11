import os
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, ACADEMIC_WRITE_ROLES

router = APIRouter()


class PensumItemCreate(BaseModel):
    asignatura_id: int | None = None
    carrera_id: int
    nivel_academico_id: int | None = None
    codigo_en_carrera: str | None = None
    codigo_asignatura: str | None = None
    nombre_asignatura: str | None = None
    resolucion: str | None = None
    prerrequisito: str | None = None
    horas: int | None = None
    orden: int | None = None
    malla_id: int | None = 1


class PensumItemRead(BaseModel):
    id: int
    asignatura_id: int
    asignatura_nombre: str
    asignatura_codigo: str
    carrera_id: int
    carrera_nombre: str
    nivel_academico_id: int | None = None
    nivel_nombre: str | None = None
    codigo_en_carrera: str | None = None
    resolucion: str | None = None
    prerrequisito: str | None = None
    horas: int | None = None
    orden: int | None = None
    malla_id: int | None = 1


class PensumCodigoUpdate(BaseModel):
    asignatura_id: int
    carrera_id: int
    codigo_en_carrera: str | None = None


_SELECT = """
    SELECT p.id, p.asignatura_id, a.nombre AS asignatura_nombre, a.codigo AS asignatura_codigo,
           p.carrera_id, c.nombre AS carrera_nombre,
           p.nivel_academico_id, n.nombre AS nivel_nombre,
           COALESCE(p.codigo_en_carrera, a.codigo) AS codigo_en_carrera,
           COALESCE(p.resolucion, a.resolucion) AS resolucion,
           COALESCE(p.prerrequisito, a.prerrequisito) AS prerrequisito,
           COALESCE(p.horas, a.horas_semanales) AS horas,
           COALESCE(p.orden, 1) AS orden,
           COALESCE(p.malla_id, 1) AS malla_id
    FROM sgetecba.pensum p
    JOIN sgetecba.asignaturas a ON a.id = p.asignatura_id AND a.eliminado_en IS NULL
    JOIN sgetecba.carreras c ON c.id = p.carrera_id AND c.eliminado_en IS NULL
    LEFT JOIN sgetecba.niveles_academicos n ON n.id = p.nivel_academico_id
"""


@router.get("/versiones", response_model=list[int])
def get_versiones_pensum(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> list[int]:
    rows = db.execute(
        text("SELECT DISTINCT anio FROM sgetecba.pensum WHERE eliminado_en IS NULL ORDER BY anio")
    ).scalars().all()
    return list(rows)


@router.get("", response_model=list[PensumItemRead])
def get_pensum(
    carrera_id: int | None = Query(default=None),
    asignatura_id: int | None = Query(default=None),
    nivel_academico_id: int | None = Query(default=None),
    malla_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> list[PensumItemRead]:
    conditions: list[str] = ["p.eliminado_en IS NULL"]
    params: dict = {}
    if carrera_id:
        conditions.append("p.carrera_id = :carrera_id")
        params["carrera_id"] = carrera_id
    if asignatura_id:
        conditions.append("p.asignatura_id = :asignatura_id")
        params["asignatura_id"] = asignatura_id
    if nivel_academico_id:
        conditions.append("p.nivel_academico_id = :nivel_academico_id")
        params["nivel_academico_id"] = nivel_academico_id
    if malla_id:
        conditions.append("p.malla_id = :malla_id")
        params["malla_id"] = malla_id
    else:
        # Si no se especifica malla_id, usar la malla que esté activa
        malla_activa_id = db.execute(
            text("SELECT id FROM sgetecba.mallas_curriculares WHERE activo = TRUE ORDER BY id DESC LIMIT 1")
        ).scalar()
        if malla_activa_id:
            conditions.append("p.malla_id = :malla_id")
            params["malla_id"] = malla_activa_id

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    rows = db.execute(
        text(f"{_SELECT} {where} ORDER BY p.nivel_academico_id NULLS LAST, p.orden NULLS LAST, p.id"),
        params,
    ).mappings().all()
    return [PensumItemRead(**dict(r)) for r in rows]


@router.post("", response_model=PensumItemRead, status_code=status.HTTP_201_CREATED)
def create_pensum_item(
    data: PensumItemCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> PensumItemRead:
    asig_id = data.asignatura_id

    # Si no se pasó asignatura_id, buscar por código o crear una nueva asignatura
    if not asig_id:
        if not data.codigo_asignatura or not data.nombre_asignatura:
            raise HTTPException(status_code=400, detail="Se requiere código y nombre de asignatura.")

        codigo_clean = data.codigo_asignatura.strip().upper()
        nombre_clean = data.nombre_asignatura.strip().upper()

        found_asig = db.execute(
            text("SELECT id FROM sgetecba.asignaturas WHERE UPPER(codigo) = :cod AND eliminado_en IS NULL"),
            {"cod": codigo_clean},
        ).scalar_one_or_none()

        if found_asig:
            asig_id = found_asig
            # Actualizar datos auxiliares si vienen
            db.execute(text("""
                UPDATE sgetecba.asignaturas
                SET resolucion = COALESCE(:res, resolucion),
                    prerrequisito = COALESCE(:prerreq, prerrequisito),
                    horas_semanales = COALESCE(:hrs, horas_semanales)
                WHERE id = :id
            """), {"res": data.resolucion, "prerreq": data.prerrequisito, "hrs": data.horas, "id": asig_id})
        else:
            asig_id = db.execute(text("""
                INSERT INTO sgetecba.asignaturas (codigo, nombre, nombre_normalizado, resolucion, prerrequisito, horas_semanales, activo)
                VALUES (:cod, :nom, :nom, :res, :prerreq, :hrs, true)
                RETURNING id
            """), {
                "cod": codigo_clean,
                "nom": nombre_clean,
                "res": data.resolucion,
                "prerreq": data.prerrequisito,
                "hrs": data.horas or 30,
            }).scalar_one()

    mid = data.malla_id or 1

    # Verificar si ya existe en pensum para esta malla
    existing_id = db.execute(text("""
        SELECT id FROM sgetecba.pensum
        WHERE asignatura_id = :asig_id AND carrera_id = :car_id
          AND (nivel_academico_id IS NOT DISTINCT FROM :nivel_id)
          AND (malla_id IS NOT DISTINCT FROM :malla_id)
          AND eliminado_en IS NULL
        LIMIT 1
    """), {
        "asig_id": asig_id,
        "car_id": data.carrera_id,
        "nivel_id": data.nivel_academico_id,
        "malla_id": mid,
    }).scalar_one_or_none()

    if existing_id:
        db.execute(text("""
            UPDATE sgetecba.pensum
            SET codigo_en_carrera = COALESCE(:cod, codigo_en_carrera),
                resolucion = COALESCE(:res, resolucion),
                prerrequisito = COALESCE(:prerreq, prerrequisito),
                horas = COALESCE(:hrs, horas),
                orden = COALESCE(:ord, orden)
            WHERE id = :id
        """), {
            "cod": data.codigo_en_carrera or data.codigo_asignatura,
            "res": data.resolucion,
            "prerreq": data.prerrequisito,
            "hrs": data.horas,
            "ord": data.orden,
            "id": existing_id,
        })
        new_id = existing_id
    else:
        new_id = db.execute(text("""
            INSERT INTO sgetecba.pensum (asignatura_id, carrera_id, nivel_academico_id, codigo_en_carrera, resolucion, prerrequisito, horas, orden, malla_id)
            VALUES (:asig_id, :car_id, :nivel_id, :cod, :res, :prerreq, :hrs, :ord, :malla_id)
            RETURNING id
        """), {
            "asig_id": asig_id,
            "car_id": data.carrera_id,
            "nivel_id": data.nivel_academico_id,
            "cod": data.codigo_en_carrera or data.codigo_asignatura,
            "res": data.resolucion,
            "prerreq": data.prerrequisito,
            "hrs": data.horas or 30,
            "ord": data.orden or 1,
            "malla_id": mid,
        }).scalar_one()

    db.commit()
    row = db.execute(text(f"{_SELECT} WHERE p.id = :id"), {"id": new_id}).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Error al crear el ítem de pensum.")
    return PensumItemRead(**dict(row))


@router.delete("/{pensum_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_pensum_item(
    pensum_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> None:
    result = db.execute(text("DELETE FROM sgetecba.pensum WHERE id = :id"), {"id": pensum_id})
    if result.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ítem de pensum no encontrado.")
    db.commit()


@router.post("/importar-excel/{carrera_id}")
def importar_malla_excel(
    carrera_id: int,
    malla_id: int = Query(default=1),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> dict:
    """Importa todas las asignaturas oficiales del Excel MALLAS RIIT para la carrera especificada."""
    import openpyxl

    carrera = db.execute(
        text("SELECT id, codigo, nombre FROM sgetecba.carreras WHERE id = :id"),
        {"id": carrera_id},
    ).mappings().first()
    if not carrera:
        raise HTTPException(status_code=404, detail="Carrera no encontrada.")

    car_codigo = carrera["codigo"].upper()
    car_nombre = carrera["nombre"].upper()

    # Mapeo de códigos entre Excel y BD
    alias_map = {
        "IDI": ["ING", "IDI", "INGL"],
        "SIS": ["SIS", "SIST"],
        "ELE": ["ELE", "ELEC"],
        "ENF": ["ENF", "ENFERM"],
        "FIS": ["FIS", "FISIO"],
        "RXR": ["RAX", "RXR", "RAYOS"],
        "CCI": ["CCI", "CONST"],
        "CPV": ["CPV", "COMUN"],
        "AIN": ["AUT", "AIN", "AUTOM"],
        "ADE": ["ADM", "ADE", "ADMIN"],
        "CGE": ["CON", "CGE", "CONTAD"],
        "CIA": ["COM", "CIA", "ADUAN"],
        "DGR": ["DIS", "DGR", "GRAF"],
        "EIN": ["ECI", "EIN", "ECON"],
        "GMA": ["GMA", "AMBIEN"],
        "GPG": ["GPG", "PETROL"],
        "MKT": ["MCA", "MKT", "MERCAD"],
        "TEL": ["TEL", "TELEC"],
    }

    match_codes = alias_map.get(car_codigo, [car_codigo])

    excel_path = Path(r"c:\Users\wilson\Desktop\tecba\sgetecba\NUEVOSISTEMA\Sistema_SGE_TECBA\MALLAS RIIT TECBA 18-25.xlsx")
    if not excel_path.exists():
        raise HTTPException(status_code=500, detail="Archivo Excel MALLAS RIIT no encontrado.")

    wb = openpyxl.load_workbook(str(excel_path), data_only=True)
    ws = wb["MALLAS-EXTERNO RIIT"]

    # Mapa de niveles: curso 1 -> 3 (1er Semestre), curso 2 -> 4 (2do Semestre), etc.
    # Si la carrera es anual: curso 1 -> 9 (1er Año), etc.
    nivel_map = {
        1: 3, 2: 4, 3: 5, 4: 6, 5: 7, 6: 8
    }

    items_cargados = 0
    in_career = False

    for row in ws.iter_rows(min_row=4, values_only=True):
        car_name_cell = str(row[2]).strip().upper() if row[2] else ""
        car_code_cell = str(row[5]).strip().upper() if row[5] else ""

        # Verificar si la fila pertenece a la carrera
        matches = any(m in car_code_cell or m in car_name_cell for m in match_codes)
        if car_name_cell and any(m in car_name_cell for m in match_codes):
            in_career = True
        elif car_name_cell and not any(m in car_name_cell for m in match_codes) and not car_name_cell.startswith("CARGA"):
            in_career = False

        if (matches or in_career) and row[3] is not None and row[4]:
            orden_num = int(row[3]) if isinstance(row[3], (int, float)) else 1
            asig_code = str(row[4]).strip().upper()
            resolucion = str(row[6]).strip() if row[6] else None
            asig_nom = str(row[7]).strip().upper() if row[7] else ""
            curso_num = int(row[8]) if isinstance(row[8], (int, float)) else 1
            horas = int(row[9]) if isinstance(row[9], (int, float)) else 30
            req = str(row[10]).strip() if row[10] else "0"

            nivel_id = nivel_map.get(curso_num, 3)

            # 1. Crear o buscar asignatura
            asig_id = db.execute(
                text("SELECT id FROM sgetecba.asignaturas WHERE UPPER(codigo) = :cod AND eliminado_en IS NULL"),
                {"cod": asig_code},
            ).scalar_one_or_none()

            if asig_id:
                db.execute(text("""
                    UPDATE sgetecba.asignaturas
                    SET resolucion = COALESCE(:res, resolucion),
                        prerrequisito = :prerreq,
                        horas_semanales = :hrs
                    WHERE id = :id
                """), {"res": resolucion, "prerreq": req, "hrs": horas, "id": asig_id})
            else:
                asig_id = db.execute(text("""
                    INSERT INTO sgetecba.asignaturas (codigo, nombre, nombre_normalizado, resolucion, prerrequisito, horas_semanales, activo)
                    VALUES (:cod, :nom, :nom, :res, :prerreq, :hrs, true)
                    RETURNING id
                """), {
                    "cod": asig_code,
                    "nom": asig_nom,
                    "res": resolucion,
                    "prerreq": req,
                    "hrs": horas,
                }).scalar_one()

            # 2. Registrar en pensum con malla_id
            existing_p = db.execute(text("""
                SELECT id FROM sgetecba.pensum
                WHERE asignatura_id = :asig_id AND carrera_id = :car_id AND nivel_academico_id = :niv_id AND malla_id = :mid
            """), {"asig_id": asig_id, "car_id": carrera_id, "niv_id": nivel_id, "mid": malla_id}).scalar_one_or_none()

            if existing_p:
                db.execute(text("""
                    UPDATE sgetecba.pensum
                    SET resolucion = :res, prerrequisito = :prerreq, horas = :hrs, orden = :ord
                    WHERE id = :id
                """), {"res": resolucion, "prerreq": req, "hrs": horas, "ord": orden_num, "id": existing_p})
            else:
                db.execute(text("""
                    INSERT INTO sgetecba.pensum (asignatura_id, carrera_id, nivel_academico_id, codigo_en_carrera, resolucion, prerrequisito, horas, orden, malla_id)
                    VALUES (:asig_id, :car_id, :niv_id, :cod, :res, :prerreq, :hrs, :ord, :mid)
                """), {
                    "asig_id": asig_id,
                    "car_id": carrera_id,
                    "niv_id": nivel_id,
                    "cod": asig_code,
                    "res": resolucion,
                    "prerreq": req,
                    "hrs": horas,
                    "ord": orden_num,
                    "mid": malla_id,
                })

            items_cargados += 1

    db.commit()
    return {
        "ok": True,
        "carrera": car_nombre,
        "asignaturas_importadas": items_cargados,
    }


class ClonarCarreraPayload(BaseModel):
    carrera_id: int
    malla_origen_id: int = 1
    malla_destino_id: int

@router.post("/clonar-carrera")
def clonar_carrera_pensum(
    payload: ClonarCarreraPayload,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
):
    """Clona las asignaturas de una carrera desde una malla origen hacia la malla destino."""
    if payload.malla_origen_id == payload.malla_destino_id:
        raise HTTPException(status_code=400, detail="Malla origen y destino no pueden ser iguales.")

    items = db.execute(text("""
        SELECT asignatura_id, nivel_academico_id, codigo_en_carrera, resolucion, prerrequisito, horas, orden
        FROM sgetecba.pensum
        WHERE carrera_id = :car_id AND malla_id = :origen_id AND eliminado_en IS NULL
    """), {"car_id": payload.carrera_id, "origen_id": payload.malla_origen_id}).mappings().all()

    if not items:
        raise HTTPException(status_code=404, detail="No se encontraron materias en la malla origen para esta carrera.")

    # Eliminar previas en la malla destino
    db.execute(text("""
        DELETE FROM sgetecba.pensum
        WHERE carrera_id = :car_id AND malla_id = :destino_id
    """), {"car_id": payload.carrera_id, "destino_id": payload.malla_destino_id})

    for it in items:
        db.execute(text("""
            INSERT INTO sgetecba.pensum (malla_id, carrera_id, asignatura_id, nivel_academico_id, codigo_en_carrera, resolucion, prerrequisito, horas, orden)
            VALUES (:mid, :cid, :aid, :nid, :cod, :res, :prerreq, :hrs, :ord)
        """), {
            "mid": payload.malla_destino_id,
            "cid": payload.carrera_id,
            "aid": it["asignatura_id"],
            "nid": it["nivel_academico_id"],
            "cod": it["codigo_en_carrera"],
            "res": it["resolucion"],
            "prerreq": it["prerrequisito"],
            "hrs": it["horas"],
            "ord": it["orden"],
        })

    db.commit()
    return {
        "ok": True,
        "materias_clonadas": len(items),
        "message": f"Se clonaron {len(items)} asignaturas a la nueva malla.",
    }
