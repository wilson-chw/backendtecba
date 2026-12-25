# C:\work mio\sgetecba\backend\app\api\v1\routes\horario_clases.py

from typing import Optional
import json
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.deps import get_db, get_current_user
from app.core.roles import HORARIO_CLASES_READ_ROLES, HORARIO_CLASES_WRITE_ROLES
from app.schemas.clases_planificadas import (
    HorarioClaseAdminCreate,
    HorarioClaseAdminUpdate,
    HorarioClaseAdminRead,
    OfertaConHorarios,
)
from app.crud import clases_planificadas_crud as crud

router = APIRouter()


@router.get("/exportar-excel")
def exportar_horarios_excel(
    periodo_academico_id: int = Query(..., description="ID del período académico"),
    carrera_id: Optional[int] = Query(None),
    turno_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Genera y descarga el archivo Excel con los horarios y el pensum del período/carrera."""
    from app.services.horarios_excel import exportar_plantilla_horarios
    if current_user["role_code"] not in HORARIO_CLASES_READ_ROLES:
        raise HTTPException(status_code=403, detail="Sin permiso para exportar horarios.")

    excel_bytes = exportar_plantilla_horarios(
        db=db,
        periodo_academico_id=periodo_academico_id,
        carrera_id=carrera_id,
        turno_id=turno_id,
    )

    filename = f"Horarios_Periodo_{periodo_academico_id}"
    if carrera_id:
        filename += f"_Carrera_{carrera_id}"
    filename += ".xlsx"

    return Response(
        content=excel_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/importar-excel-progreso")
async def importar_horarios_progreso(
    periodo_academico_id: int = Query(..., description="ID del período académico"),
    carrera_id: Optional[int] = Query(None),
    limpiar_anteriores: bool = Query(True, description="Borrar horarios anteriores de las carreras a importar"),
    file: UploadFile = File(...),
    current_user=Depends(get_current_user),
) -> StreamingResponse:
    """Importa horarios desde Excel con progreso en tiempo real (NDJSON)."""
    if current_user["role_code"] not in HORARIO_CLASES_WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Solo administradores y secretaría pueden importar horarios.")

    nombre = file.filename or ""
    if not nombre.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="El archivo debe tener extensión .xlsx")

    contenido = await file.read()
    if len(contenido) > 20 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="El archivo supera el límite de 20 MB.")

    def generador():
        from app.services.horarios_excel import importar_horarios_excel_stream
        db = SessionLocal()
        try:
            for linea in importar_horarios_excel_stream(
                db=db,
                file_bytes=contenido,
                periodo_academico_id=periodo_academico_id,
                carrera_id_default=carrera_id,
                limpiar_anteriores=limpiar_anteriores,
            ):
                yield linea
        except Exception as exc:
            yield json.dumps({
                "tipo": "error",
                "error": f"Error general al procesar el archivo: {exc}",
            }, ensure_ascii=False) + "\n"
        finally:
            db.close()

    return StreamingResponse(
        generador(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/por-periodo", response_model=list[OfertaConHorarios])
def horarios_por_periodo(
    periodo_academico_id: int = Query(..., description="ID del período académico"),
    carrera_id: Optional[int] = Query(None),
    turno_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    if current_user["role_code"] not in HORARIO_CLASES_READ_ROLES:
        raise HTTPException(status_code=403, detail="Sin permiso para ver horarios.")
    return crud.listar_ofertas_con_horarios(db, periodo_academico_id, carrera_id, turno_id)


@router.get("", response_model=list[HorarioClaseAdminRead])
def listar_horarios(
    oferta_asignatura_id: Optional[int] = Query(None),
    docente_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    if current_user["role_code"] not in HORARIO_CLASES_READ_ROLES:
        raise HTTPException(status_code=403, detail="Sin permiso para ver horarios.")
    return crud.listar_horarios_admin(db, oferta_asignatura_id, docente_id)


@router.post("", response_model=HorarioClaseAdminRead, status_code=201)
def crear_horario(
    payload: HorarioClaseAdminCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    if current_user["role_code"] not in HORARIO_CLASES_WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Solo ADMIN puede crear horarios.")
    try:
        return crud.crear_horario_admin(db, payload)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.put("/{horario_id}", response_model=HorarioClaseAdminRead)
def actualizar_horario(
    horario_id: int,
    payload: HorarioClaseAdminUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    if current_user["role_code"] not in HORARIO_CLASES_WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Solo ADMIN puede modificar horarios.")
    try:
        horario = crud.actualizar_horario_admin(db, horario_id, payload)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    if not horario:
        raise HTTPException(status_code=404, detail="Horario no encontrado.")
    return horario


@router.delete("/{horario_id}", status_code=204)
def eliminar_horario(
    horario_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    if current_user["role_code"] not in HORARIO_CLASES_WRITE_ROLES:
        raise HTTPException(status_code=403, detail="Solo ADMIN puede eliminar horarios.")
    if not crud.eliminar_horario_admin(db, horario_id):
        raise HTTPException(status_code=404, detail="Horario no encontrado.")


@router.get("/{horario_id}", response_model=HorarioClaseAdminRead)
def obtener_horario(
    horario_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    if current_user["role_code"] not in HORARIO_CLASES_READ_ROLES:
        raise HTTPException(status_code=403, detail="Sin permiso.")
    horario = crud.obtener_horario_admin(db, horario_id)
    if not horario:
        raise HTTPException(status_code=404, detail="Horario no encontrado.")
    return horario