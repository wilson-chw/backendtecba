from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.core.roles import ACADEMIC_READ_ROLES, DOCENTE_ONLY_ROLES
from pydantic import BaseModel

from app.schemas.docente import (
    AsignaturaDocente,
    DetalleOfertaDocente,
    HorarioOfertaCreate,
    HorarioOfertaOut,
    OfertaDisponible,
)
from app.schemas.estudiantes import EstudianteRead
from app.services.docente_service import (
    asignarse_a_oferta,
    crear_horario_y_sesiones,
    divorciarse_de_oferta,
    eliminar_horario_docente,
    get_estudiantes_de_oferta,
    get_horario_docente,
    get_mis_asignaturas,
    get_ofertas_disponibles,
)


class _AsignarseIn(BaseModel):
    oferta_asignatura_id: int


class _AsignarseOut(BaseModel):
    ok: bool
    asignacion_id: int

router = APIRouter()


@router.get("/mis-asignaturas", response_model=list[AsignaturaDocente])
def mis_asignaturas(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*DOCENTE_ONLY_ROLES)),
) -> list[AsignaturaDocente]:
    try:
        return get_mis_asignaturas(db, usuario_id=current_user["user_id"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/asignaturas/{oferta_id}/estudiantes", response_model=DetalleOfertaDocente)
def estudiantes_de_oferta(
    oferta_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*DOCENTE_ONLY_ROLES)),
) -> DetalleOfertaDocente:
    try:
        return get_estudiantes_de_oferta(db, usuario_id=current_user["user_id"], oferta_id=oferta_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/asignaturas/{oferta_id}/planilla-pdf")
def descargar_planilla_asistencia_oferta(
    oferta_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES, *DOCENTE_ONLY_ROLES)),
):
    from app.services.planilla_pdf import generar_planilla_asistencia_oferta
    try:
        pdf_bytes = generar_planilla_asistencia_oferta(db, oferta_id=oferta_id)
        if not pdf_bytes:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No se encontró la oferta especificada.")
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f"inline; filename=planilla_asistencia_oferta_{oferta_id}.pdf"
            },
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@router.get("/mis-estudiantes", response_model=list[EstudianteRead])
def mis_estudiantes(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*DOCENTE_ONLY_ROLES)),
) -> list[EstudianteRead]:
    docente_row = db.execute(
        text("SELECT id FROM sgetecba.docentes WHERE usuario_id = :uid AND eliminado_en IS NULL LIMIT 1"),
        {"uid": current_user["user_id"]},
    ).first()

    if not docente_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="El usuario no tiene un docente asociado.")

    docente_id = docente_row[0]

    rows = db.execute(text("""
        SELECT DISTINCT
            e.id,
            e.cedula_identidad,
            e.nombres,
            e.apellido_paterno,
            e.apellido_materno,
            COALESCE(e.nombre_completo, '') AS nombre_completo,
            e.phone                         AS telefono,
            e.correo,
            e.genero_id,
            g.nombre                        AS genero_nombre,
            e.estado_estudiante_id,
            ee.nombre                       AS estado_estudiante_nombre,
            e.observacion,
            e.activo
        FROM sgetecba.estudiantes e
        JOIN sgetecba.inscripciones i ON i.estudiante_id = e.id
            AND i.eliminado_en IS NULL AND i.activo = true
        JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
            AND oa.eliminado_en IS NULL
        JOIN sgetecba.periodos_academicos pa ON pa.id = oa.periodo_academico_id
            AND pa.eliminado_en IS NULL
            AND pa.actual = true
            AND pa.activo = true
        JOIN sgetecba.asignaciones_docente ad ON ad.oferta_asignatura_id = oa.id
            AND ad.docente_id = :docente_id
            AND ad.activo = true AND ad.eliminado_en IS NULL
        LEFT JOIN sgetecba.generos g ON g.id = e.genero_id
        LEFT JOIN sgetecba.estados_estudiante ee ON ee.id = e.estado_estudiante_id
        WHERE e.eliminado_en IS NULL
        ORDER BY nombre_completo
    """), {"docente_id": docente_id}).mappings().all()

    return [
        EstudianteRead(
            id=int(r["id"]),
            cedula_identidad=r.get("cedula_identidad"),
            nombres=r["nombres"],
            apellido_paterno=r.get("apellido_paterno"),
            apellido_materno=r.get("apellido_materno"),
            nombre_completo=r["nombre_completo"],
            telefono=r.get("telefono"),
            correo=r.get("correo"),
            genero_id=r.get("genero_id"),
            genero_nombre=r.get("genero_nombre"),
            estado_estudiante_id=int(r["estado_estudiante_id"]) if r.get("estado_estudiante_id") else None,
            estado_estudiante_nombre=r.get("estado_estudiante_nombre"),
            observacion=r.get("observacion"),
            activo=bool(r["activo"]),
        )
        for r in rows
    ]


@router.get("/horario", response_model=list[HorarioOfertaOut])
def mi_horario(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*DOCENTE_ONLY_ROLES)),
) -> list[HorarioOfertaOut]:
    try:
        return get_horario_docente(db, usuario_id=current_user["user_id"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/horario", response_model=HorarioOfertaOut, status_code=status.HTTP_201_CREATED)
def crear_horario(
    payload: HorarioOfertaCreate,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*DOCENTE_ONLY_ROLES)),
) -> HorarioOfertaOut:
    try:
        return crear_horario_y_sesiones(db, usuario_id=current_user["user_id"], payload=payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/asignaciones/{asignacion_id}/horario", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_horario(
    asignacion_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*DOCENTE_ONLY_ROLES)),
) -> None:
    try:
        eliminar_horario_docente(db, usuario_id=current_user["user_id"], asignacion_id=asignacion_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/ofertas-disponibles", response_model=list[OfertaDisponible])
def ofertas_disponibles(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*DOCENTE_ONLY_ROLES)),
) -> list[OfertaDisponible]:
    try:
        return get_ofertas_disponibles(db, usuario_id=current_user["user_id"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/asignarse", response_model=_AsignarseOut, status_code=status.HTTP_201_CREATED)
def asignarse(
    payload: _AsignarseIn,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*DOCENTE_ONLY_ROLES)),
) -> _AsignarseOut:
    try:
        result = asignarse_a_oferta(db, usuario_id=current_user["user_id"], oferta_asignatura_id=payload.oferta_asignatura_id)
        return _AsignarseOut(**result)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/asignaciones/{asignacion_id}", status_code=status.HTTP_204_NO_CONTENT)
def divorciarse(
    asignacion_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*DOCENTE_ONLY_ROLES)),
) -> None:
    try:
        divorciarse_de_oferta(db, usuario_id=current_user["user_id"], asignacion_id=asignacion_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc