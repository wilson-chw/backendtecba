from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, ADMIN_ONLY
from app.schemas.common import (
    PageMeta,
    PaginatedResponse,
    ReglaPromocionCreate,
    ReglaPromocionRead,
    ReglaPromocionUpdate,
)

# Tabla reglas_promocion_modalidad no existe en el rediseno de Santi (2026-06-18).
# Estos endpoints devuelven respuestas vacías para no romper el frontend.

router = APIRouter()

_EMPTY_PAGE: PaginatedResponse[ReglaPromocionRead] = PaginatedResponse(
    items=[],
    meta=PageMeta(page=1, page_size=50, total=0, total_pages=0),
)


@router.get("", response_model=PaginatedResponse[ReglaPromocionRead])
def get_reglas(
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> PaginatedResponse[ReglaPromocionRead]:
    return _EMPTY_PAGE


@router.get("/aplicable/buscar", response_model=ReglaPromocionRead | None)
def get_regla_aplicable(
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> None:
    return None


@router.get("/{regla_id}", response_model=ReglaPromocionRead)
def get_regla(
    regla_id: int,
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> ReglaPromocionRead:
    raise HTTPException(status_code=404, detail="Regla no encontrada.")


@router.post("", response_model=ReglaPromocionRead, status_code=201)
def crear_regla(
    data: ReglaPromocionCreate,
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
) -> ReglaPromocionRead:
    raise HTTPException(status_code=501, detail="Módulo reglas de promoción no implementado en esta versión.")


@router.put("/{regla_id}", response_model=ReglaPromocionRead)
def actualizar_regla(
    regla_id: int,
    data: ReglaPromocionUpdate,
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
) -> ReglaPromocionRead:
    raise HTTPException(status_code=404, detail="Regla no encontrada.")


@router.delete("/{regla_id}", status_code=204)
def eliminar_regla(
    regla_id: int,
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
) -> None:
    raise HTTPException(status_code=404, detail="Regla no encontrada.")
