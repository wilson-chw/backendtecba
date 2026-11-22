from math import ceil

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, ACADEMIC_WRITE_ROLES, CATALOG_READ_ROLES
from app.realtime.service import ACADEMIC_ROLE_CODES, emit_entity_event
from app.schemas.common import (
    CarreraCreate,
    CarreraRead,
    CarreraUpdate,
    PageMeta,
    PaginatedResponse,
)

router = APIRouter()

_ROLES_CARRERA_READ  = CATALOG_READ_ROLES
_ROLES_CARRERA_WRITE = ACADEMIC_WRITE_ROLES

_ALLOWED_UPDATE_FIELDS = {"codigo", "nombre", "nombre_oficial", "duracion", "activo", "modalidad_academica_id", "facultad_id"}

_SELECT_CARRERA = """
    SELECT c.id, c.codigo, c.nombre, c.nombre_oficial, c.duracion, c.activo,
           c.modalidad_academica_id, ma.nombre AS modalidad_nombre,
           c.facultad_id, f.nombre AS facultad_nombre
    FROM sgetecba.carreras c
    LEFT JOIN sgetecba.facultades f ON f.id = c.facultad_id AND f.eliminado_en IS NULL
    LEFT JOIN sgetecba.modalidades_academicas ma ON ma.id = c.modalidad_academica_id
"""


@router.get("", response_model=PaginatedResponse[CarreraRead])
def get_carreras(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=500),
    facultad_id: int | None = Query(default=None),
    modalidad_academica_id: int | None = Query(default=None),
    periodo_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_CARRERA_READ)),
) -> PaginatedResponse[CarreraRead]:
    extra = ""
    params: dict = {"offset": (page - 1) * page_size, "limit": page_size}
    if facultad_id is not None:
        extra += " AND c.facultad_id = :facultad_id"
        params["facultad_id"] = facultad_id
    if modalidad_academica_id is not None:
        extra += " AND c.modalidad_academica_id = :modalidad_academica_id"
        params["modalidad_academica_id"] = modalidad_academica_id
    if periodo_id is not None:
        extra += """ AND (
            c.modalidad_academica_id = (SELECT p.modalidad_academica_id FROM sgetecba.periodos_academicos p WHERE p.id = :periodo_id)
            OR EXISTS (SELECT 1 FROM sgetecba.ofertas_asignaturas oa WHERE oa.carrera_id = c.id AND oa.periodo_academico_id = :periodo_id)
            OR EXISTS (SELECT 1 FROM sgetecba.planes_pago_estudiante pp WHERE pp.carrera_id = c.id AND pp.periodo_academico_id = :periodo_id)
        )"""
        params["periodo_id"] = periodo_id

    total = db.execute(
        text(f"SELECT COUNT(*) FROM sgetecba.carreras c WHERE c.eliminado_en IS NULL{extra}"),
        params,
    ).scalar() or 0
    total_pages = ceil(total / page_size) if total else 0

    rows = db.execute(
        text(f"{_SELECT_CARRERA} WHERE c.eliminado_en IS NULL{extra} ORDER BY c.nombre OFFSET :offset LIMIT :limit"),
        params,
    ).mappings().all()

    return PaginatedResponse(
        items=[CarreraRead.model_validate(dict(row)) for row in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=total_pages),
    )


@router.get("/{carrera_id}", response_model=CarreraRead)
def get_carrera(
    carrera_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*_ROLES_CARRERA_READ)),
) -> CarreraRead:
    row = db.execute(
        text(f"{_SELECT_CARRERA} WHERE c.id = :id AND c.eliminado_en IS NULL"),
        {"id": carrera_id},
    ).mappings().first()

    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Carrera no encontrada.")

    return CarreraRead.model_validate(dict(row))


@router.post("", response_model=CarreraRead, status_code=status.HTTP_201_CREATED)
def crear_carrera(
    data: CarreraCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*_ROLES_CARRERA_WRITE)),
) -> CarreraRead:
    existe = db.execute(
        text("SELECT id FROM sgetecba.carreras WHERE codigo = :codigo AND eliminado_en IS NULL"),
        {"codigo": data.codigo},
    ).first()

    if existe:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ya existe una carrera con ese código.")

    new_id = db.execute(
        text("""
            INSERT INTO sgetecba.carreras
                (codigo, nombre, nombre_oficial, duracion, modalidad_academica_id, facultad_id, activo, creado_en, actualizado_en)
            VALUES
                (:codigo, :nombre, :nombre_oficial, :duracion, :modalidad_academica_id, :facultad_id, true, NOW(), NOW())
            RETURNING id
        """),
        {
            "codigo": data.codigo,
            "nombre": data.nombre,
            "nombre_oficial": data.nombre_oficial,
            "duracion": data.duracion,
            "modalidad_academica_id": data.modalidad_academica_id,
            "facultad_id": data.facultad_id,
        },
    ).scalar_one()

    db.commit()
    row = db.execute(
        text(f"{_SELECT_CARRERA} WHERE c.id = :id AND c.eliminado_en IS NULL"),
        {"id": new_id},
    ).mappings().first()
    emit_entity_event(
        entity="carrera",
        action="created",
        record_id=row["id"],
        user_id=current_user["user_id"],
        module="carreras",
        payload={"codigo": row["codigo"], "nombre": row["nombre"]},
        related_modules=["dashboard"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )
    return CarreraRead.model_validate(dict(row))


@router.put("/{carrera_id}", response_model=CarreraRead)
def actualizar_carrera(
    carrera_id: int,
    data: CarreraUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*_ROLES_CARRERA_WRITE)),
) -> CarreraRead:
    existente = db.execute(
        text("SELECT id FROM sgetecba.carreras WHERE id = :id AND eliminado_en IS NULL"),
        {"id": carrera_id},
    ).first()

    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Carrera no encontrada.")

    campos = {k: v for k, v in data.model_dump(exclude_unset=True).items() if k in _ALLOWED_UPDATE_FIELDS}
    if not campos:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sin campos para actualizar.")

    set_clause = ", ".join(f"{k} = :{k}" for k in campos)
    campos["id"] = carrera_id

    db.execute(
        text(f"""
            UPDATE sgetecba.carreras
            SET {set_clause}, actualizado_en = NOW()
            WHERE id = :id
        """),
        campos,
    )

    db.commit()
    row = db.execute(
        text(f"{_SELECT_CARRERA} WHERE c.id = :id AND c.eliminado_en IS NULL"),
        {"id": carrera_id},
    ).mappings().first()
    emit_entity_event(
        entity="carrera",
        action="updated",
        record_id=row["id"],
        user_id=current_user["user_id"],
        module="carreras",
        payload={"codigo": row["codigo"], "nombre": row["nombre"]},
        related_modules=["dashboard"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )
    return CarreraRead.model_validate(dict(row))


@router.delete("/{carrera_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_carrera(
    carrera_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*_ROLES_CARRERA_WRITE)),
) -> None:
    existente = db.execute(
        text("SELECT id FROM sgetecba.carreras WHERE id = :id AND eliminado_en IS NULL"),
        {"id": carrera_id},
    ).first()

    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Carrera no encontrada.")

    db.execute(
        text("UPDATE sgetecba.carreras SET eliminado_en = NOW(), activo = false WHERE id = :id"),
        {"id": carrera_id},
    )
    db.commit()
    emit_entity_event(
        entity="carrera",
        action="deleted",
        record_id=carrera_id,
        user_id=current_user["user_id"],
        module="carreras",
        related_modules=["dashboard"],
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )