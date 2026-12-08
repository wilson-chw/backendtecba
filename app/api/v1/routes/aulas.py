from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.core.roles import ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO

router = APIRouter(prefix="/aulas", tags=["Aulas"])


class AulaCreate(BaseModel):
    codigo: str = Field(..., min_length=1, max_length=30)
    nombre: str = Field(..., min_length=1, max_length=120)
    capacidad: int = Field(default=30, ge=1, le=500)
    ubicacion: Optional[str] = Field(default=None, max_length=150)


class AulaUpdate(BaseModel):
    codigo: Optional[str] = Field(default=None, min_length=1, max_length=30)
    nombre: Optional[str] = Field(default=None, min_length=1, max_length=120)
    capacidad: Optional[int] = Field(default=None, ge=1, le=500)
    ubicacion: Optional[str] = Field(default=None, max_length=150)
    activo: Optional[bool] = None


def _ensure_aulas_table(db: Session) -> None:
    db.execute(text("""
        CREATE TABLE IF NOT EXISTS sgetecba.aulas (
            id SERIAL PRIMARY KEY,
            codigo VARCHAR(30) NOT NULL UNIQUE,
            nombre VARCHAR(120) NOT NULL,
            capacidad INTEGER NOT NULL DEFAULT 30,
            ubicacion VARCHAR(150),
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            creado_en TIMESTAMP NOT NULL DEFAULT NOW(),
            actualizado_en TIMESTAMP NOT NULL DEFAULT NOW()
        )
    """))
    db.commit()


@router.get("")
def listar_aulas(
    solo_activas: bool = True,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    _ensure_aulas_table(db)
    where_sql = "WHERE activo = TRUE" if solo_activas else ""
    rows = db.execute(
        text(f"""
            SELECT id, codigo, nombre, capacidad, ubicacion, activo, creado_en
            FROM sgetecba.aulas
            {where_sql}
            ORDER BY codigo ASC, nombre ASC
        """)
    ).mappings().all()
    return {"items": [dict(r) for r in rows]}


@router.post("", status_code=status.HTTP_201_CREATED)
def crear_aula(
    payload: AulaCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO)),
):
    _ensure_aulas_table(db)
    existe = db.execute(
        text("SELECT id FROM sgetecba.aulas WHERE LOWER(codigo) = LOWER(:codigo)"),
        {"codigo": payload.codigo.strip()},
    ).first()
    if existe:
        raise HTTPException(status_code=409, detail="Ya existe un aula con ese código.")

    row = db.execute(
        text("""
            INSERT INTO sgetecba.aulas (codigo, nombre, capacidad, ubicacion)
            VALUES (:codigo, :nombre, :capacidad, :ubicacion)
            RETURNING id, codigo, nombre, capacidad, ubicacion, activo
        """),
        {
            "codigo": payload.codigo.strip().upper(),
            "nombre": payload.nombre.strip(),
            "capacidad": payload.capacidad,
            "ubicacion": payload.ubicacion.strip() if payload.ubicacion else None,
        },
    ).mappings().first()
    db.commit()
    return dict(row)


@router.patch("/{aula_id}")
def actualizar_aula(
    aula_id: int,
    payload: AulaUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO)),
):
    _ensure_aulas_table(db)
    actual = db.execute(
        text("SELECT id FROM sgetecba.aulas WHERE id = :id"),
        {"id": aula_id},
    ).first()
    if not actual:
        raise HTTPException(status_code=404, detail="Aula no encontrada.")

    updates = []
    params: dict = {"id": aula_id}
    if payload.codigo is not None:
        updates.append("codigo = :codigo")
        params["codigo"] = payload.codigo.strip().upper()
    if payload.nombre is not None:
        updates.append("nombre = :nombre")
        params["nombre"] = payload.nombre.strip()
    if payload.capacidad is not None:
        updates.append("capacidad = :capacidad")
        params["capacidad"] = payload.capacidad
    if payload.ubicacion is not None:
        updates.append("ubicacion = :ubicacion")
        params["ubicacion"] = payload.ubicacion.strip() or None
    if payload.activo is not None:
        updates.append("activo = :activo")
        params["activo"] = payload.activo

    if not updates:
        raise HTTPException(status_code=400, detail="No se enviaron campos para actualizar.")

    updates.append("actualizado_en = NOW()")
    row = db.execute(
        text(f"""
            UPDATE sgetecba.aulas
            SET {', '.join(updates)}
            WHERE id = :id
            RETURNING id, codigo, nombre, capacidad, ubicacion, activo
        """),
        params,
    ).mappings().first()
    db.commit()
    return dict(row)


@router.delete("/{aula_id}")
def eliminar_aula(
    aula_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO)),
):
    _ensure_aulas_table(db)
    res = db.execute(
        text("UPDATE sgetecba.aulas SET activo = FALSE, actualizado_en = NOW() WHERE id = :id RETURNING id"),
        {"id": aula_id},
    ).first()
    if not res:
        raise HTTPException(status_code=404, detail="Aula no encontrada.")
    db.commit()
    return {"ok": True, "id": aula_id}
