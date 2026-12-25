import asyncio
from functools import partial

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import IMPORT_WRITE_ROLES
from app.realtime.service import IMPORT_ROLE_CODES, emit_entity_event

router = APIRouter()

ALLOWED_EXTENSIONS = {".xlsx", ".xls"}
MAX_FILE_SIZE = 20 * 1024 * 1024


class ImportacionResponse(BaseModel):
    tipo: str
    ok: bool
    carreras: int
    asignaturas: int
    estudiantes: int
    inscripciones: int
    asistencias: int
    usuarios: int
    advertencias: list[str]
    errores: list[str]


@router.post("", response_model=ImportacionResponse, status_code=status.HTTP_200_OK)
async def importar_datos_excel(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*IMPORT_WRITE_ROLES)),
) -> ImportacionResponse:
    from app.services.importacion_service import importar_excel
    filename = file.filename or ""
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Archivo no permitido. Solo se aceptan: {', '.join(ALLOWED_EXTENSIONS)}",
        )

    file_bytes = await file.read()
    if len(file_bytes) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="El archivo supera el límite de 20 MB.",
        )

    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(
        None, partial(importar_excel, db=db, file_bytes=file_bytes, filename=filename)
    )

    emit_entity_event(
        entity="importacion",
        action="updated",
        record_id=filename or "importacion",
        user_id=current_user["user_id"],
        module="dashboard",
        payload={
            "carreras": result.carreras,
            "asignaturas": result.asignaturas,
            "estudiantes": result.estudiantes,
            "inscripciones": result.inscripciones,
            "asistencias": result.asistencias,
            "usuarios": result.usuarios,
        },
        related_modules=["carreras", "asignaturas", "estudiantes", "matriculaciones", "asistencias", "dashboard"],
        allowed_role_codes=IMPORT_ROLE_CODES,
    )

    return ImportacionResponse(
        tipo=result.tipo,
        ok=result.ok,
        carreras=result.carreras,
        asignaturas=result.asignaturas,
        estudiantes=result.estudiantes,
        inscripciones=result.inscripciones,
        asistencias=result.asistencias,
        usuarios=result.usuarios,
        advertencias=result.advertencias[:50],
        errores=result.errores[:20],
    )