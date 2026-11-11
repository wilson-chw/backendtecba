from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ATTENDANCE_READ_ROLES, ATTENDANCE_WRITE_ROLES
from app.crud.faltas_crud import get_falta_by_id, justificar_falta, list_faltas
from app.schemas.faltas import FaltaJustificarUpdate, FaltaRead

router = APIRouter()


@router.get("", response_model=list[FaltaRead])
def get_faltas(
    inscripcion_id: int | None = Query(default=None),
    estudiante_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ATTENDANCE_READ_ROLES)),
) -> list[FaltaRead]:
    if inscripcion_id is None and estudiante_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Debe proveer al menos inscripcion_id o estudiante_id.",
        )
    return list_faltas(db=db, inscripcion_id=inscripcion_id, estudiante_id=estudiante_id)


@router.patch("/{falta_id}/justificar", response_model=FaltaRead)
def justificar(
    falta_id: int,
    data: FaltaJustificarUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ATTENDANCE_WRITE_ROLES)),
) -> FaltaRead:
    falta = justificar_falta(db=db, falta_id=falta_id, data=data, user_id=current_user["user_id"])
    if not falta:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Falta no encontrada.")
    return falta