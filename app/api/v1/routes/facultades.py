from math import ceil

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, ACADEMIC_WRITE_ROLES
from app.schemas.common import PageMeta, PaginatedResponse
from app.schemas.facultades import FacultadCreate, FacultadRead, FacultadUpdate

router = APIRouter()

_SELECT = """
    SELECT id, codigo, nombre, descripcion, activo
    FROM sgetecba.facultades
    WHERE eliminado_en IS NULL
"""


@router.get("", response_model=PaginatedResponse[FacultadRead])
def get_facultades(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    solo_activas: bool = Query(default=False),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> PaginatedResponse[FacultadRead]:
    where = "WHERE eliminado_en IS NULL"
    if solo_activas:
        where += " AND activo = TRUE"
    total = db.execute(text(f"SELECT COUNT(*) FROM sgetecba.facultades {where}")).scalar() or 0
    rows = db.execute(
        text(f"SELECT id, codigo, nombre, descripcion, activo FROM sgetecba.facultades {where} ORDER BY nombre OFFSET :off LIMIT :lim"),
        {"off": (page - 1) * page_size, "lim": page_size},
    ).mappings().all()
    return PaginatedResponse(
        items=[FacultadRead.model_validate(dict(r)) for r in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=ceil(total / page_size) if total else 0),
    )


@router.get("/{facultad_id}", response_model=FacultadRead)
def get_facultad(
    facultad_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> FacultadRead:
    row = db.execute(
        text(f"{_SELECT} AND id = :id"),
        {"id": facultad_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Facultad no encontrada.")
    return FacultadRead.model_validate(dict(row))


@router.post("", response_model=FacultadRead, status_code=status.HTTP_201_CREATED)
def crear_facultad(
    data: FacultadCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> FacultadRead:
    existing = db.execute(
        text("SELECT id FROM sgetecba.facultades WHERE codigo = :codigo AND eliminado_en IS NULL"),
        {"codigo": data.codigo},
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ya existe una facultad con ese código.")
    new_id = db.execute(
        text("""
            INSERT INTO sgetecba.facultades (codigo, nombre, descripcion)
            VALUES (:codigo, :nombre, :descripcion)
            RETURNING id
        """),
        data.model_dump(),
    ).scalar_one()
    db.commit()
    row = db.execute(text(f"{_SELECT} AND id = :id"), {"id": new_id}).mappings().first()
    return FacultadRead.model_validate(dict(row))


@router.put("/{facultad_id}", response_model=FacultadRead)
def actualizar_facultad(
    facultad_id: int,
    data: FacultadUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> FacultadRead:
    row = db.execute(text(f"{_SELECT} AND id = :id"), {"id": facultad_id}).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Facultad no encontrada.")
    updates = {k: v for k, v in data.model_dump().items() if v is not None}
    if not updates:
        return FacultadRead.model_validate(dict(row))
    set_clause = ", ".join(f"{k} = :{k}" for k in updates)
    updates["id"] = facultad_id
    db.execute(text(f"UPDATE sgetecba.facultades SET {set_clause}, actualizado_en = now() WHERE id = :id"), updates)
    db.commit()
    row = db.execute(text(f"{_SELECT} AND id = :id"), {"id": facultad_id}).mappings().first()
    return FacultadRead.model_validate(dict(row))


@router.delete("/{facultad_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_facultad(
    facultad_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> None:
    en_uso = db.execute(
        text("SELECT COUNT(*) FROM sgetecba.carreras WHERE facultad_id = :id AND eliminado_en IS NULL"),
        {"id": facultad_id},
    ).scalar() or 0
    if en_uso:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"No se puede eliminar: {en_uso} carrera(s) pertenecen a esta facultad.",
        )
    result = db.execute(
        text("UPDATE sgetecba.facultades SET eliminado_en = now() WHERE id = :id AND eliminado_en IS NULL"),
        {"id": facultad_id},
    )
    if result.rowcount == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Facultad no encontrada.")
    db.commit()
