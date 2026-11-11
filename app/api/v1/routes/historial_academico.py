from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, ACADEMIC_WRITE_ROLES
from app.schemas.common import (
    HistorialAcademicoCreate,
    HistorialAcademicoRead,
    PageMeta,
    PaginatedResponse,
)

# Tabla historial_academico no existe en el rediseno de Santi (2026-06-18).
# Estos endpoints devuelven respuestas vacías para no romper el frontend.

router = APIRouter()

_EMPTY_PAGE: PaginatedResponse[HistorialAcademicoRead] = PaginatedResponse(
    items=[],
    meta=PageMeta(page=1, page_size=20, total=0, total_pages=0),
)


@router.get("", response_model=PaginatedResponse[HistorialAcademicoRead])
def get_historial(
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> PaginatedResponse[HistorialAcademicoRead]:
    return _EMPTY_PAGE


@router.get("/estudiante/{estudiante_id}", response_model=list[HistorialAcademicoRead])
def get_historial_por_estudiante(
    estudiante_id: int,
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> list[HistorialAcademicoRead]:
    return []


@router.get("/avance/{estudiante_id}/{carrera_id}")
def get_avance_academico(
    estudiante_id: int,
    carrera_id: int,
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> dict:
    return {
        "estudiante_id": estudiante_id,
        "carrera_id": carrera_id,
        "carrera_nombre": None,
        "total_pensum": 0,
        "aprobadas": [],
        "reprobadas": [],
        "pendientes": [],
        "disponibles": [],
        "bloqueadas": [],
        "en_riesgo_academico": False,
        "accion_riesgo": None,
        "regla_aplicada": None,
    }


@router.post("", response_model=HistorialAcademicoRead, status_code=201)
def crear_historial(
    data: HistorialAcademicoCreate,
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> HistorialAcademicoRead:
    from fastapi import HTTPException
    raise HTTPException(status_code=501, detail="Módulo historial académico no implementado en esta versión.")
