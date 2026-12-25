from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_WRITE_ROLES, ATTENDANCE_READ_ROLES, ATTENDANCE_WRITE_ROLES, SESSION_ROLES
from app.realtime.service import ATTENDANCE_ROLE_CODES, emit_entity_event
from app.crud.sesiones_crud import (
    cambiar_estado_sesion,
    confirmar_asistencia_asistente,
    create_licencia,
    create_sesion,
    delete_licencia,
    delete_sesion,
    get_alumnos_para_sesion,
    get_sesion_by_id,
    guardar_asistencia_docente,
    list_licencias,
    list_sesiones,
    obtener_o_crear_sesion_hoy,
    update_licencia,
    update_sesion,
)
from app.schemas.sesiones import (
    AlumnoParaSesionRead,
    ConfirmarAsistenciaAsistentePayload,
    GuardarAsistenciaDocentePayload,
    LicenciaCreate,
    LicenciaRead,
    LicenciaUpdate,
    SesionCreate,
    SesionRead,
    SesionUpdate,
)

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
    return list_sesiones(
        db=db,
        oferta_asignatura_id=oferta_asignatura_id,
        asignacion_docente_id=asignacion_docente_id,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
    )


@router.get("/hoy", response_model=SesionRead)
def sesion_de_hoy(
    oferta_asignatura_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*SESSION_ROLES)),
) -> SesionRead:
    """Obtiene la sesión de clase de la fecha actual para la oferta, o la inicializa si aún no existe."""
    return obtener_o_crear_sesion_hoy(
        db=db,
        oferta_asignatura_id=oferta_asignatura_id,
        user_id=current_user.get("user_id"),
    )


@router.post("", response_model=SesionRead, status_code=status.HTTP_201_CREATED)
def crear_sesion(
    data: SesionCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*SESSION_ROLES)),
) -> SesionRead:
    return create_sesion(db=db, data=data, user_id=current_user.get("user_id"))


@router.get("/licencias", response_model=list[LicenciaRead])
def listar_licencias(
    estudiante_id: int | None = Query(default=None),
    fecha: date | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ATTENDANCE_READ_ROLES)),
) -> list[LicenciaRead]:
    """Lista las licencias y permisos registrados por la Asistente Académica."""
    return list_licencias(db=db, estudiante_id=estudiante_id, fecha=fecha)


@router.post("/licencias", response_model=LicenciaRead, status_code=status.HTTP_201_CREATED)
def registrar_licencia(
    data: LicenciaCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> LicenciaRead:
    """Registra un permiso/licencia previo para un estudiante."""
    if data.fecha_fin < data.fecha_inicio:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La fecha de fin no puede ser anterior a la fecha de inicio.",
        )
    if data.actualizar_estado and data.fecha_fin < date.today():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se puede aplicar una licencia temporal cuya fecha de fin ya pasó.",
        )
    return create_licencia(db=db, data=data, user_id=current_user["user_id"])


@router.patch("/licencias/{licencia_id}", response_model=LicenciaRead)
def actualizar_licencia(
    licencia_id: int,
    data: LicenciaUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> LicenciaRead:
    """Actualiza las fechas o el motivo de una licencia temporal existente."""
    if data.fecha_fin < data.fecha_inicio:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La fecha de fin no puede ser anterior a la fecha de inicio.",
        )
    if data.fecha_fin < date.today():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La fecha de fin no puede ser anterior a hoy.",
        )
    licencia = update_licencia(db=db, licencia_id=licencia_id, data=data)
    if not licencia:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Licencia no encontrada.")
    return licencia


@router.delete("/licencias/{licencia_id}", status_code=status.HTTP_204_NO_CONTENT)
def anular_licencia(
    licencia_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> None:
    if not delete_licencia(db=db, licencia_id=licencia_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Licencia no encontrada.")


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
    estado: str,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ATTENDANCE_WRITE_ROLES)),
) -> SesionRead:
    sesion = get_sesion_by_id(db=db, sesion_id=sesion_id)
    if not sesion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesión no encontrada.")

    resultado = cambiar_estado_sesion(db=db, sesion_id=sesion_id, estado=estado)
    if not resultado:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesión no encontrada.")
    return resultado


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


@router.post("/{sesion_id}/guardar-docente", response_model=SesionRead)
def guardar_lista_docente(
    sesion_id: int,
    payload: GuardarAsistenciaDocentePayload,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*SESSION_ROLES)),
) -> SesionRead:
    """Toma rápida del docente: marca Presente o Falta alumno por alumno y deja la sesión en Pendiente de Confirmación."""
    sesion = get_sesion_by_id(db=db, sesion_id=sesion_id)
    if not sesion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesión no encontrada.")

    # Solo ADMIN puede guardar sobre una sesión ya confirmada o pendiente de confirmación
    rol_actual = current_user.get("role_code", "")
    if sesion.estado_sesion in ("PENDIENTE_CONFIRMACION", "CONFIRMADA", "CONFIRMADA_SIN_DOCENTE"):
        if rol_actual != "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"La sesión ya está en estado '{sesion.estado_sesion}'. Solo el Administrador puede modificarla.",
            )

    resultado = guardar_asistencia_docente(
        db=db,
        sesion_id=sesion_id,
        payload=payload,
        user_id=current_user.get("user_id", 0),
    )
    emit_entity_event(
        entity="sesion_asistencia",
        action="saved_by_docente",
        record_id=sesion_id,
        user_id=current_user.get("user_id", 0),
        module="asistencias",
        allowed_role_codes=ATTENDANCE_ROLE_CODES,
    )
    return resultado


@router.post("/{sesion_id}/confirmar-asistente", response_model=SesionRead)
def confirmar_lista_asistente(
    sesion_id: int,
    payload: ConfirmarAsistenciaAsistentePayload,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> SesionRead:
    """La Asistente confirma el aula (cambia a verde). Permite rectificar alumnos (ej: de Presente a Falta/Retraso)."""
    sesion = get_sesion_by_id(db=db, sesion_id=sesion_id)
    if not sesion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sesión no encontrada.")

    # Sesiones ya CONFIRMADAS solo pueden ser editadas por ADMIN
    rol_actual = current_user.get("role_code", "")
    if sesion.estado_sesion in ("CONFIRMADA", "CONFIRMADA_SIN_DOCENTE"):
        if rol_actual != "ADMIN":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"El aula ya fue confirmada. Solo el Administrador puede re-confirmarla o editarla.",
            )

    resultado = confirmar_asistencia_asistente(
        db=db,
        sesion_id=sesion_id,
        payload=payload,
        user_id=current_user.get("user_id", 0),
    )
    emit_entity_event(
        entity="sesion_asistencia",
        action="confirmed",
        record_id=sesion_id,
        user_id=current_user.get("user_id", 0),
        module="asistencias",
        allowed_role_codes=ATTENDANCE_ROLE_CODES,
    )
    return resultado


@router.get("/{sesion_id}/planilla-pdf")
def planilla_pdf(
    sesion_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*SESSION_ROLES)),
) -> Response:
    from app.services.planilla_pdf import generar_planilla_sesion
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
