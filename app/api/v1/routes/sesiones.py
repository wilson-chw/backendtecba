from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ATTENDANCE_WRITE_ROLES, SESSION_ROLES
from app.crud.sesiones_crud import (
    cambiar_estado_sesion,
    create_sesion,
    delete_sesion,
    get_alumnos_para_sesion,
    get_sesion_by_id,
    list_sesiones,
    update_sesion,
)
from app.schemas.sesiones import AlumnoParaSesionRead, SesionCreate, SesionRead, SesionUpdate
from app.services.planilla_pdf import generar_planilla_sesion

router = APIRouter()


@router.get("", response_model=list[SesionRead])
def listar_sesiones(
    oferta_asignatura_id: int | None = Query(default=None),
    asignacion_docente_id: int | None = Query(default=None),
    fecha_desde: date | None = Query(default=None),
    fecha_hasta: date | None = Query(default=None),
    sin_asistencia: bool = Query(default=False),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*SESSION_ROLES)),
) -> list[SesionRead]:
    if sin_asistencia and oferta_asignatura_id:
        rows = db.execute(text("""
            SELECT
                sa.id,
                sa.oferta_asignatura_id,
                sa.asignacion_docente_id,
                sa.fecha_clase,
                sa.hora_inicio,
                sa.hora_fin,
                sa.estado_sesion,
                sa.creado_en,
                sa.actualizado_en,
                a.nombre  AS asignatura_nombre,
                CONCAT(d.nombres, ' ', d.apellidos) AS docente_nombre
            FROM sgetecba.sesiones_asistencia sa
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = sa.oferta_asignatura_id
            JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
            LEFT JOIN sgetecba.asignaciones_docente ad ON ad.id = sa.asignacion_docente_id
            LEFT JOIN sgetecba.docentes d ON d.id = ad.docente_id
            WHERE sa.oferta_asignatura_id = :oferta_id
              AND sa.eliminado_en IS NULL
              AND sa.estado_sesion != 'CANCELADA'
              AND NOT EXISTS (
                SELECT 1
                FROM sgetecba.detalle_asistencia da
                WHERE da.sesion_asistencia_id = sa.id
                  AND da.eliminado_en IS NULL
              )
            ORDER BY sa.fecha_clase ASC
        """), {"oferta_id": oferta_asignatura_id}).mappings().all()
        result = []
        for r in rows:
            try:
                result.append(SesionRead.model_validate(dict(r)))
            except Exception:
                pass
        return result

    return list_sesiones(
        db=db,
        oferta_asignatura_id=oferta_asignatura_id,
        asignacion_docente_id=asignacion_docente_id,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
    )


@router.post("", response_model=SesionRead, status_code=status.HTTP_201_CREATED)
def crear_sesion(
    data: SesionCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*SESSION_ROLES)),
) -> SesionRead:
    try:
        return create_sesion(db=db, data=data)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Conflicto al crear la sesión.") from exc


@router.get("/{sesion_id}", response_model=SesionRead)
def obtener_sesion(
    sesion_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*SESSION_ROLES)),
) -> SesionRead:
    sesion = get_sesion_by_id(db=db, sesion_id=sesion_id)
    if not sesion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesión no encontrada.")
    return sesion


@router.put("/{sesion_id}", response_model=SesionRead)
def editar_sesion(
    sesion_id: int,
    data: SesionUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*SESSION_ROLES)),
) -> SesionRead:
    sesion = update_sesion(db=db, sesion_id=sesion_id, data=data)
    if not sesion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesión no encontrada.")
    return sesion


@router.patch("/{sesion_id}/estado", response_model=SesionRead)
def cambiar_estado(
    sesion_id: int,
    estado: Literal["PROGRAMADA", "ABIERTA", "CERRADA", "CANCELADA"],
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ATTENDANCE_WRITE_ROLES)),
) -> SesionRead:
    sesion = get_sesion_by_id(db=db, sesion_id=sesion_id)
    if not sesion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesión no encontrada.")

    transiciones_validas: dict[str, list[str]] = {
        "PROGRAMADA": ["ABIERTA", "CANCELADA"],
        "ABIERTA":    ["CERRADA", "CANCELADA"],
        "CERRADA":    ["ABIERTA"],
        "CANCELADA":  [],
    }
    estado_actual = sesion.estado_sesion or "PROGRAMADA"
    if estado not in transiciones_validas.get(estado_actual, []):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"No se puede cambiar de '{estado_actual}' a '{estado}'.",
        )

    resultado = cambiar_estado_sesion(db=db, sesion_id=sesion_id, estado=estado)
    if not resultado:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesión no encontrada.")
    return resultado


@router.get("/{sesion_id}/planilla-pdf")
def planilla_pdf(
    sesion_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*SESSION_ROLES)),
) -> Response:
    sesion = get_sesion_by_id(db=db, sesion_id=sesion_id)
    if not sesion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesión no encontrada.")
    pdf_bytes = generar_planilla_sesion(db=db, sesion_id=sesion_id)
    nombre = f"planilla_sesion_{sesion_id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={nombre}"},
    )


@router.delete("/{sesion_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_sesion(
    sesion_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*SESSION_ROLES)),
) -> None:
    if not delete_sesion(db=db, sesion_id=sesion_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesión no encontrada.")


@router.get("/{sesion_id}/alumnos", response_model=list[AlumnoParaSesionRead])
def alumnos_para_pasar_lista(
    sesion_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*SESSION_ROLES)),
) -> list[AlumnoParaSesionRead]:
    sesion = get_sesion_by_id(db=db, sesion_id=sesion_id)
    if not sesion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesión no encontrada.")
    return get_alumnos_para_sesion(db=db, sesion_id=sesion_id)