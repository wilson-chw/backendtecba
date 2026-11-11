from math import ceil

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, ACADEMIC_WRITE_ROLES
from app.realtime.service import ACADEMIC_ROLE_CODES, emit_entity_event
from app.schemas.common import (
    AsignaturaCreate,
    AsignaturaRead,
    AsignaturaUpdate,
    PageMeta,
    PaginatedResponse,
)

router = APIRouter()

_ROLES_ASIGNATURA_READ  = ACADEMIC_READ_ROLES
_ROLES_ASIGNATURA_WRITE = ACADEMIC_WRITE_ROLES

_ALLOWED_UPDATE_FIELDS = {"codigo", "nombre"}

_SELECT_ASIGNATURA = """
    SELECT
        a.id,
        a.codigo,
        a.nombre,
        COALESCE(a.nombre_normalizado, a.nombre) AS nombre_normalizado,
        a.activo,
        COALESCE(
            array_agg(DISTINCT c.nombre ORDER BY c.nombre) FILTER (WHERE c.id IS NOT NULL),
            ARRAY[]::varchar[]
        ) AS carreras
    FROM sgetecba.asignaturas a
    LEFT JOIN sgetecba.pensum p ON p.asignatura_id = a.id
    LEFT JOIN sgetecba.carreras c ON c.id = p.carrera_id AND c.eliminado_en IS NULL
"""


def _row_to_read(row: dict) -> AsignaturaRead:
    return AsignaturaRead(
        id=row["id"],
        codigo=row["codigo"],
        nombre=row["nombre"],
        nombre_normalizado=row["nombre_normalizado"],
        activo=row.get("activo", True),
        carreras=list(row["carreras"]) if row["carreras"] else [],
    )


@router.get("", response_model=PaginatedResponse[AsignaturaRead])
def get_asignaturas(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=300),
    search: str | None = Query(default=None),
    carrera_id: int | None = Query(default=None),
    sin_carrera: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ASIGNATURA_READ)),
) -> PaginatedResponse[AsignaturaRead]:
    filters = "WHERE a.eliminado_en IS NULL"
    params: dict = {"offset": (page - 1) * page_size, "limit": page_size}

    if search:
        filters += " AND (a.nombre ILIKE :search OR a.codigo ILIKE :search)"
        params["search"] = f"%{search.strip()}%"

    if carrera_id:
        filters += " AND EXISTS (SELECT 1 FROM sgetecba.pensum p2 WHERE p2.asignatura_id = a.id AND p2.carrera_id = :carrera_id)"
        params["carrera_id"] = carrera_id

    if sin_carrera:
        filters += " AND NOT EXISTS (SELECT 1 FROM sgetecba.pensum p2 WHERE p2.asignatura_id = a.id)"

    total = db.execute(
        text(f"SELECT COUNT(*) FROM sgetecba.asignaturas a {filters}"),
        params,
    ).scalar() or 0
    total_pages = ceil(total / page_size) if total else 0

    rows = db.execute(
        text(f"""
            {_SELECT_ASIGNATURA}
            {filters}
            GROUP BY a.id, a.codigo, a.nombre, a.nombre_normalizado, a.activo
            ORDER BY a.nombre
            OFFSET :offset LIMIT :limit
        """),
        params,
    ).mappings().all()

    return PaginatedResponse(
        items=[_row_to_read(dict(r)) for r in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=total_pages),
    )


@router.get("/{asignatura_id}", response_model=AsignaturaRead)
def get_asignatura(
    asignatura_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_ASIGNATURA_READ)),
) -> AsignaturaRead:
    row = db.execute(
        text(f"""
            {_SELECT_ASIGNATURA}
            WHERE a.id = :id AND a.eliminado_en IS NULL
            GROUP BY a.id, a.codigo, a.nombre, a.nombre_normalizado, a.activo
        """),
        {"id": asignatura_id},
    ).mappings().first()

    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asignatura no encontrada.")

    return _row_to_read(dict(row))


@router.post("", response_model=AsignaturaRead, status_code=status.HTTP_201_CREATED)
def crear_asignatura(
    data: AsignaturaCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*_ROLES_ASIGNATURA_WRITE)),
) -> AsignaturaRead:
    existe = db.execute(
        text("SELECT id FROM sgetecba.asignaturas WHERE codigo = :codigo AND eliminado_en IS NULL"),
        {"codigo": data.codigo},
    ).first()

    if existe:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ya existe una asignatura con ese código.")

    new_id = db.execute(
        text("""
            INSERT INTO sgetecba.asignaturas (codigo, nombre, nombre_normalizado, activo, creado_en, actualizado_en)
            VALUES (:codigo, :nombre, :nombre_normalizado, true, NOW(), NOW())
            RETURNING id
        """),
        {
            "codigo": data.codigo,
            "nombre": data.nombre,
            "nombre_normalizado": data.nombre.strip().lower(),
        },
    ).scalar_one()

    db.commit()

    row = db.execute(
        text(f"""
            {_SELECT_ASIGNATURA}
            WHERE a.id = :id AND a.eliminado_en IS NULL
            GROUP BY a.id, a.codigo, a.nombre, a.nombre_normalizado, a.activo
        """),
        {"id": new_id},
    ).mappings().first()

    emit_entity_event(
        entity="asignatura",
        action="created",
        record_id=new_id,
        user_id=current_user["user_id"],
        module="asignaturas",
        payload={"codigo": data.codigo, "nombre": data.nombre},
        related_modules=["dashboard"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )
    return _row_to_read(dict(row))


@router.put("/{asignatura_id}", response_model=AsignaturaRead)
def actualizar_asignatura(
    asignatura_id: int,
    data: AsignaturaUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*_ROLES_ASIGNATURA_WRITE)),
) -> AsignaturaRead:
    existente = db.execute(
        text("SELECT id FROM sgetecba.asignaturas WHERE id = :id AND eliminado_en IS NULL"),
        {"id": asignatura_id},
    ).first()

    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asignatura no encontrada.")

    campos_raw = {k: v for k, v in data.model_dump(exclude_unset=True).items() if k in _ALLOWED_UPDATE_FIELDS}
    if not campos_raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sin campos para actualizar.")

    campos: dict = {}
    if "codigo" in campos_raw:
        campos["codigo"] = campos_raw["codigo"]
    if "nombre" in campos_raw:
        campos["nombre"] = campos_raw["nombre"]
        campos["nombre_normalizado"] = campos_raw["nombre"].strip().lower()
    if "activo" in campos_raw:
        campos["activo"] = campos_raw["activo"]

    set_clause = ", ".join(f"{k} = :{k}" for k in campos)
    campos["id"] = asignatura_id

    db.execute(
        text(f"UPDATE sgetecba.asignaturas SET {set_clause}, actualizado_en = NOW() WHERE id = :id"),
        campos,
    )
    db.commit()

    row = db.execute(
        text(f"""
            {_SELECT_ASIGNATURA}
            WHERE a.id = :id AND a.eliminado_en IS NULL
            GROUP BY a.id, a.codigo, a.nombre, a.nombre_normalizado, a.activo
        """),
        {"id": asignatura_id},
    ).mappings().first()

    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asignatura no encontrada.")

    emit_entity_event(
        entity="asignatura",
        action="updated",
        record_id=asignatura_id,
        user_id=current_user["user_id"],
        module="asignaturas",
        payload={"codigo": dict(row)["codigo"], "nombre": dict(row)["nombre"]},
        related_modules=["dashboard"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )
    return _row_to_read(dict(row))


@router.delete("/{asignatura_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_asignatura(
    asignatura_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*_ROLES_ASIGNATURA_WRITE)),
) -> None:
    existente = db.execute(
        text("SELECT id FROM sgetecba.asignaturas WHERE id = :id AND eliminado_en IS NULL"),
        {"id": asignatura_id},
    ).first()

    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asignatura no encontrada.")

    db.execute(
        text("UPDATE sgetecba.asignaturas SET eliminado_en = NOW(), activo = false WHERE id = :id"),
        {"id": asignatura_id},
    )
    db.commit()
    emit_entity_event(
        entity="asignatura",
        action="deleted",
        record_id=asignatura_id,
        user_id=current_user["user_id"],
        module="asignaturas",
        related_modules=["dashboard"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )