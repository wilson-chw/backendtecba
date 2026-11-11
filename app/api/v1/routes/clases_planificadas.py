# C:\work mio\sgetecba\backend\app\api\v1\routes\clases_planificadas.py

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_current_user
from app.core.roles import CLASES_PLANIFICADAS_READ_ROLES, CLASES_PLANIFICADAS_WRITE_ROLES
from app.schemas.clases_planificadas import (
    ClasePlanificadaCreate,
    ClasePlanificadaEstadoUpdate,
    ClasePlanificadaRead,
)
from app.crud import clases_planificadas_crud as crud

router = APIRouter()


@router.get("", response_model=list[ClasePlanificadaRead])
def listar_clases(
    oferta_asignatura_id: Optional[int] = Query(None),
    docente_id: Optional[int] = Query(None),
    fecha_desde: Optional[str] = Query(None),
    fecha_hasta: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    if current_user["role_code"] not in CLASES_PLANIFICADAS_READ_ROLES:
        raise HTTPException(status_code=403, detail="Sin permiso para ver clases planificadas.")
    return crud.listar_clases(db, oferta_asignatura_id, docente_id, fecha_desde, fecha_hasta)


@router.post("", response_model=ClasePlanificadaRead, status_code=201)
def crear_clase(
    payload: ClasePlanificadaCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    if current_user["role_code"] not in CLASES_PLANIFICADAS_WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Sin permiso para crear clases planificadas.")
    try:
        return crud.crear_clase(db, payload)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.patch("/{clase_id}/estado", response_model=ClasePlanificadaRead)
def cambiar_estado(
    clase_id: int,
    payload: ClasePlanificadaEstadoUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    if current_user["role_code"] not in CLASES_PLANIFICADAS_WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Sin permiso para modificar estado.")
    try:
        clase = crud.cambiar_estado_clase(db, clase_id, payload)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    if not clase:
        raise HTTPException(status_code=404, detail="Clase planificada no encontrada.")
    return clase


@router.delete("/{clase_id}", status_code=204)
def eliminar_clase(
    clase_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    if current_user["role_code"] not in CLASES_PLANIFICADAS_WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Sin permiso para eliminar clases.")
    try:
        eliminado = crud.eliminar_clase(db, clase_id)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    if not eliminado:
        raise HTTPException(status_code=404, detail="Clase planificada no encontrada.")
    return


@router.get("/{clase_id}", response_model=ClasePlanificadaRead)
def obtener_clase(
    clase_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    if current_user["role_code"] not in CLASES_PLANIFICADAS_READ_ROLES:
        raise HTTPException(status_code=403, detail="Sin permiso.")
    clase = crud.obtener_clase(db, clase_id)
    if not clase:
        raise HTTPException(status_code=404, detail="Clase planificada no encontrada.")
    return clase