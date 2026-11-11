from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, ADMIN_ONLY

router = APIRouter()


class TurnoCreate(BaseModel):
    codigo: str
    nombre: str


class TurnoUpdate(BaseModel):
    codigo: str | None = None
    nombre: str | None = None
    activo: bool | None = None


class TurnoRead(BaseModel):
    id: int
    codigo: str
    nombre: str
    activo: bool


# ── GET /turnos ────────────────────────────────────────────────────────────────
@router.get("", response_model=list[TurnoRead])
def listar_turnos(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> list[TurnoRead]:
    rows = db.execute(
        text("SELECT id, codigo, nombre, activo FROM sgetecba.turnos ORDER BY id")
    ).mappings().all()
    return [TurnoRead(**dict(r)) for r in rows]


# ── POST /turnos ───────────────────────────────────────────────────────────────
@router.post("", response_model=TurnoRead, status_code=status.HTTP_201_CREATED)
def crear_turno(
    data: TurnoCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
) -> TurnoRead:
    dup = db.execute(
        text("SELECT id FROM sgetecba.turnos WHERE codigo = :codigo"),
        {"codigo": data.codigo.upper()},
    ).first()
    if dup:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ya existe un turno con ese código.")

    row = db.execute(
        text("""
            INSERT INTO sgetecba.turnos (codigo, nombre, activo)
            VALUES (:codigo, :nombre, true)
            RETURNING id, codigo, nombre, activo
        """),
        {"codigo": data.codigo.upper(), "nombre": data.nombre},
    ).mappings().first()
    db.commit()
    return TurnoRead(**dict(row))


# ── PUT /turnos/{id} ───────────────────────────────────────────────────────────
@router.put("/{turno_id}", response_model=TurnoRead)
def actualizar_turno(
    turno_id: int,
    data: TurnoUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
) -> TurnoRead:
    existente = db.execute(
        text("SELECT id FROM sgetecba.turnos WHERE id = :id"),
        {"id": turno_id},
    ).first()
    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Turno no encontrado.")

    campos = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    if not campos:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sin campos para actualizar.")
    if "codigo" in campos:
        campos["codigo"] = campos["codigo"].upper()

    set_clause = ", ".join(f"{k} = :{k}" for k in campos)
    campos["id"] = turno_id
    row = db.execute(
        text(f"UPDATE sgetecba.turnos SET {set_clause} WHERE id = :id RETURNING id, codigo, nombre, activo"),
        campos,
    ).mappings().first()
    db.commit()
    return TurnoRead(**dict(row))


# ── DELETE /turnos/{id} ────────────────────────────────────────────────────────
@router.delete("/{turno_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_turno(
    turno_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
) -> None:
    existente = db.execute(
        text("SELECT id FROM sgetecba.turnos WHERE id = :id"),
        {"id": turno_id},
    ).first()
    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Turno no encontrado.")

    en_uso = db.execute(
        text("""
            SELECT 1 FROM sgetecba.ofertas_asignaturas
            WHERE turno_id = :id AND eliminado_en IS NULL LIMIT 1
        """),
        {"id": turno_id},
    ).first()
    if en_uso:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede eliminar: el turno está asignado a ofertas de asignaturas.",
        )

    db.execute(text("UPDATE sgetecba.turnos SET activo = false WHERE id = :id"), {"id": turno_id})
    db.commit()
