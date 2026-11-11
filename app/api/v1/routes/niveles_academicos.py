from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, ROLE_ADMIN

router = APIRouter()

_ROLES       = ACADEMIC_READ_ROLES
_ROLES_ADMIN = (ROLE_ADMIN,)

_SELECT = """
    SELECT
        na.id,
        na.codigo,
        na.nombre,
        na.descripcion,
        na.activo,
        COALESCE(
            array_agg(DISTINCT c.nombre ORDER BY c.nombre)
            FILTER (WHERE c.id IS NOT NULL),
            ARRAY[]::text[]
        ) AS carreras
    FROM sgetecba.niveles_academicos na
    LEFT JOIN sgetecba.ofertas_asignaturas oa
        ON oa.nivel_academico_id = na.id AND oa.eliminado_en IS NULL
    LEFT JOIN sgetecba.carreras c ON c.id = oa.carrera_id
"""

_GROUP = " GROUP BY na.id, na.codigo, na.nombre, na.descripcion, na.activo"


class NivelCreate(BaseModel):
    codigo: str
    nombre: str
    descripcion: str | None = None


class NivelUpdate(BaseModel):
    codigo: str | None = None
    nombre: str | None = None
    descripcion: str | None = None
    activo: bool | None = None


def _to_dict(row) -> dict:
    d = dict(row)
    if not isinstance(d.get("carreras"), list):
        d["carreras"] = list(d.get("carreras") or [])
    return d


@router.get("")
def listar_niveles(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES)),
):
    rows = db.execute(text(f"{_SELECT}{_GROUP} ORDER BY na.id")).mappings().all()
    return [_to_dict(r) for r in rows]


@router.post("", status_code=201)
def crear_nivel(
    data: NivelCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ADMIN)),
):
    codigo = data.codigo.strip().upper()
    if db.execute(
        text("SELECT id FROM sgetecba.niveles_academicos WHERE codigo = :c"),
        {"c": codigo},
    ).first():
        raise HTTPException(status_code=409, detail="Ya existe un nivel con ese código.")

    new_id = db.execute(
        text("""
            INSERT INTO sgetecba.niveles_academicos
                (codigo, nombre, descripcion, activo, creado_en, actualizado_en)
            VALUES (:codigo, :nombre, :descripcion, true, NOW(), NOW())
            RETURNING id
        """),
        {
            "codigo": codigo,
            "nombre": data.nombre.strip(),
            "descripcion": data.descripcion.strip() if data.descripcion else None,
        },
    ).scalar_one()
    db.commit()

    row = db.execute(
        text(f"{_SELECT} WHERE na.id = :id{_GROUP}"),
        {"id": new_id},
    ).mappings().first()
    return _to_dict(row)


@router.put("/{nivel_id}")
def actualizar_nivel(
    nivel_id: int,
    data: NivelUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ADMIN)),
):
    if not db.execute(
        text("SELECT id FROM sgetecba.niveles_academicos WHERE id = :id"),
        {"id": nivel_id},
    ).first():
        raise HTTPException(status_code=404, detail="Nivel no encontrado.")

    campos = data.model_dump(exclude_unset=True)
    if not campos:
        raise HTTPException(status_code=400, detail="Sin campos para actualizar.")

    if "codigo" in campos:
        campos["codigo"] = campos["codigo"].strip().upper()
    if "nombre" in campos:
        campos["nombre"] = campos["nombre"].strip()
    if "descripcion" in campos and campos["descripcion"]:
        campos["descripcion"] = campos["descripcion"].strip()

    set_clause = ", ".join(f"{k} = :{k}" for k in campos)
    campos["id"] = nivel_id

    db.execute(
        text(f"UPDATE sgetecba.niveles_academicos SET {set_clause}, actualizado_en = NOW() WHERE id = :id"),
        campos,
    )
    db.commit()

    row = db.execute(
        text(f"{_SELECT} WHERE na.id = :id{_GROUP}"),
        {"id": nivel_id},
    ).mappings().first()
    return _to_dict(row)


@router.delete("/{nivel_id}", status_code=204)
def eliminar_nivel(
    nivel_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ADMIN)),
):
    if not db.execute(
        text("SELECT id FROM sgetecba.niveles_academicos WHERE id = :id"),
        {"id": nivel_id},
    ).first():
        raise HTTPException(status_code=404, detail="Nivel no encontrado.")

    if db.execute(
        text("""
            SELECT id FROM sgetecba.ofertas_asignaturas
            WHERE nivel_academico_id = :id AND eliminado_en IS NULL
            LIMIT 1
        """),
        {"id": nivel_id},
    ).first():
        raise HTTPException(
            status_code=409,
            detail="No se puede eliminar: hay ofertas activas que usan este nivel.",
        )

    db.execute(text("DELETE FROM sgetecba.niveles_academicos WHERE id = :id"), {"id": nivel_id})
    db.commit()
