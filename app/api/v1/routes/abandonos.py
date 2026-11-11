from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, ACADEMIC_WRITE_ROLES
from app.crud.abandonos_crud import create_abandono, get_abandono_by_id, list_abandonos, list_motivos_abandono
from app.schemas.abandonos import AbandonoCreate, AbandonoRead, MotivoAbandonoRead

router = APIRouter()


@router.get("/motivos", response_model=list[MotivoAbandonoRead])
def get_motivos_abandono(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> list[MotivoAbandonoRead]:
    return list_motivos_abandono(db=db)


@router.get("", response_model=list[AbandonoRead])
def get_abandonos(
    estudiante_id: int | None = Query(default=None),
    oferta_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> list[AbandonoRead]:
    if estudiante_id is None and oferta_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Debe proveer al menos estudiante_id u oferta_id.",
        )
    return list_abandonos(db=db, estudiante_id=estudiante_id, oferta_id=oferta_id)


@router.post("", response_model=AbandonoRead, status_code=status.HTTP_201_CREATED)
def registrar_abandono(
    data: AbandonoCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> AbandonoRead:
    try:
        abandono = create_abandono(db=db, data=data, user_id=current_user["user_id"])
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    return abandono


@router.get("/{abandono_id}", response_model=AbandonoRead)
def get_abandono(
    abandono_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> AbandonoRead:
    abandono = get_abandono_by_id(db=db, abandono_id=abandono_id)
    if not abandono:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Abandono no encontrado.")
    return abandono