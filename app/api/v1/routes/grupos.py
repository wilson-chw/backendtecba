from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO

router = APIRouter()


class GrupoRead(BaseModel):
    id: int
    codigo: str
    nombre: str
    activo: bool


class GrupoCreate(BaseModel):
    codigo: str
    nombre: str


class GrupoUpdate(BaseModel):
    codigo: str | None = None
    nombre: str | None = None
    activo: bool | None = None


@router.get("", response_model=list[GrupoRead])
def list_grupos(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO)),
) -> list[GrupoRead]:
    rows = db.execute(
        text("SELECT id, codigo, nombre, activo FROM sgetecba.grupos ORDER BY codigo")
    ).mappings().all()
    return [GrupoRead(**dict(r)) for r in rows]


@router.post("", response_model=GrupoRead, status_code=status.HTTP_201_CREATED)
def create_grupo(
    payload: GrupoCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> GrupoRead:
    codigo = payload.codigo.strip().upper()
    existing = db.execute(
        text("SELECT 1 FROM sgetecba.grupos WHERE codigo = :c"),
        {"c": codigo},
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="Ya existe un grupo con ese código.")
    row = db.execute(
        text("""
            INSERT INTO sgetecba.grupos (codigo, nombre)
            VALUES (:c, :n)
            RETURNING id, codigo, nombre, activo
        """),
        {"c": codigo, "n": payload.nombre.strip()},
    ).first()
    db.commit()
    return GrupoRead(id=row[0], codigo=row[1], nombre=row[2], activo=row[3])


@router.put("/{grupo_id}", response_model=GrupoRead)
def update_grupo(
    grupo_id: int,
    payload: GrupoUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> GrupoRead:
    row = db.execute(
        text("SELECT id, codigo, nombre, activo FROM sgetecba.grupos WHERE id = :id"),
        {"id": grupo_id},
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Grupo no encontrado.")
    new_codigo = payload.codigo.strip().upper() if payload.codigo else row[1]
    new_nombre = payload.nombre.strip() if payload.nombre is not None else row[2]
    new_activo = payload.activo if payload.activo is not None else row[3]
    updated = db.execute(
        text("""
            UPDATE sgetecba.grupos
            SET codigo = :c, nombre = :n, activo = :a
            WHERE id = :id
            RETURNING id, codigo, nombre, activo
        """),
        {"c": new_codigo, "n": new_nombre, "a": new_activo, "id": grupo_id},
    ).first()
    db.commit()
    return GrupoRead(id=updated[0], codigo=updated[1], nombre=updated[2], activo=updated[3])


@router.delete("/{grupo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_grupo(
    grupo_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> None:
    row = db.execute(
        text("SELECT 1 FROM sgetecba.grupos WHERE id = :id"),
        {"id": grupo_id},
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Grupo no encontrado.")
    used = db.execute(
        text("SELECT 1 FROM sgetecba.ofertas_asignaturas WHERE grupo_id = :id AND eliminado_en IS NULL LIMIT 1"),
        {"id": grupo_id},
    ).first()
    if used:
        raise HTTPException(status_code=400, detail="Este grupo está en uso en una o más aperturas y no puede eliminarse.")
    db.execute(text("DELETE FROM sgetecba.grupos WHERE id = :id"), {"id": grupo_id})
    db.commit()
