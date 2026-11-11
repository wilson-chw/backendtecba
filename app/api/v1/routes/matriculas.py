"""
Endpoint para la tabla 'matriculaciones' (migration_006).

Representa la matrícula de un alumno a una CARRERA + PERÍODO.
Es el paso previo a la inscripción por materia (inscripciones).

No confundir con /matriculaciones que gestiona inscripciones por materia.
"""
from datetime import date
from math import ceil
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ACADEMIC_READ_ROLES, ACADEMIC_WRITE_ROLES
from app.realtime.service import ACADEMIC_ROLE_CODES, emit_entity_event
from app.schemas.common import PageMeta, PaginatedResponse

router = APIRouter()

TIPOS_INSCRIPCION = Literal["NUEVO", "REINGRESO", "CAMBIO_CARRERA", "REINSCRIPCION"]

# ── Pydantic schemas ───────────────────────────────────────────────────────────

from pydantic import BaseModel


class MatriculaCreate(BaseModel):
    estudiante_id: int
    carrera_id: int
    periodo_academico_id: int
    tipo_inscripcion: TIPOS_INSCRIPCION = "NUEVO"
    plan_pago_id: int | None = None
    estado_pago_id: int | None = None
    turno_id: int | None = None
    grupo_id: int | None = None
    fecha_matricula: date | None = None
    observacion: str | None = None


class MatriculaUpdate(BaseModel):
    plan_pago_id: int | None = None
    estado_pago_id: int | None = None
    turno_id: int | None = None
    grupo_id: int | None = None
    tipo_inscripcion: TIPOS_INSCRIPCION | None = None
    observacion: str | None = None
    activo: bool | None = None


class MatriculaRead(BaseModel):
    id: int
    estudiante_id: int
    estudiante_nombre: str
    codigo_estudiante: str | None = None
    carrera_id: int
    carrera_nombre: str
    periodo_academico_id: int
    periodo_nombre: str
    tipo_inscripcion: str | None = None
    plan_pago_id: int | None = None
    plan_pago_nombre: str | None = None
    estado_pago_id: int | None = None
    estado_pago_nombre: str | None = None
    turno_id: int | None = None
    turno_nombre: str | None = None
    grupo_id: int | None = None
    grupo_nombre: str | None = None
    fecha_matricula: date | None = None
    observacion: str | None = None
    activo: bool


class InscripcionDeMatriculaRead(BaseModel):
    inscripcion_id: int
    oferta_asignatura_id: int
    asignatura_nombre: str
    estado_inscripcion: str | None = None
    fecha_inscripcion: date | None = None
    activo: bool


# ── Queries base ───────────────────────────────────────────────────────────────

_SELECT_MATRICULA = """
    SELECT
        m.id,
        m.estudiante_id,
        e.nombre_completo  AS estudiante_nombre,
        e.codigo_estudiante,
        m.carrera_id,
        c.nombre           AS carrera_nombre,
        m.periodo_academico_id,
        pa.nombre          AS periodo_nombre,
        m.tipo_inscripcion,
        m.plan_pago_id,
        pp.nombre          AS plan_pago_nombre,
        m.estado_pago_id,
        ep.nombre          AS estado_pago_nombre,
        m.turno_id,
        t.nombre           AS turno_nombre,
        m.grupo_id,
        g.nombre           AS grupo_nombre,
        m.fecha_matricula,
        m.observacion,
        m.activo
    FROM sgetecba.matriculaciones m
    JOIN sgetecba.estudiantes e         ON e.id  = m.estudiante_id  AND e.eliminado_en IS NULL
    JOIN sgetecba.carreras c            ON c.id  = m.carrera_id     AND c.eliminado_en IS NULL
    JOIN sgetecba.periodos_academicos pa ON pa.id = m.periodo_academico_id
    LEFT JOIN sgetecba.planes_pago   pp ON pp.id = m.plan_pago_id
    LEFT JOIN sgetecba.estados_pago  ep ON ep.id = m.estado_pago_id
    LEFT JOIN sgetecba.turnos        t  ON t.id  = m.turno_id
    LEFT JOIN sgetecba.grupos        g  ON g.id  = m.grupo_id
    WHERE m.eliminado_en IS NULL
"""


def _to_read(row: dict) -> MatriculaRead:
    return MatriculaRead(
        id=int(row["id"]),
        estudiante_id=int(row["estudiante_id"]),
        estudiante_nombre=row["estudiante_nombre"] or "",
        codigo_estudiante=row.get("codigo_estudiante"),
        carrera_id=int(row["carrera_id"]),
        carrera_nombre=row["carrera_nombre"],
        periodo_academico_id=int(row["periodo_academico_id"]),
        periodo_nombre=row["periodo_nombre"],
        tipo_inscripcion=row.get("tipo_inscripcion"),
        plan_pago_id=row.get("plan_pago_id"),
        plan_pago_nombre=row.get("plan_pago_nombre"),
        estado_pago_id=row.get("estado_pago_id"),
        estado_pago_nombre=row.get("estado_pago_nombre"),
        turno_id=row.get("turno_id"),
        turno_nombre=row.get("turno_nombre"),
        grupo_id=row.get("grupo_id"),
        grupo_nombre=row.get("grupo_nombre"),
        fecha_matricula=row.get("fecha_matricula"),
        observacion=row.get("observacion"),
        activo=bool(row["activo"]),
    )


# ── GET /matriculas ────────────────────────────────────────────────────────────
@router.get("", response_model=PaginatedResponse[MatriculaRead])
def listar_matriculas(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    estudiante_id: int | None = Query(default=None),
    carrera_id: int | None = Query(default=None),
    periodo_academico_id: int | None = Query(default=None),
    tipo_inscripcion: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> PaginatedResponse[MatriculaRead]:
    params: dict = {}
    extra = ""

    if estudiante_id is not None:
        extra += " AND m.estudiante_id = :estudiante_id"
        params["estudiante_id"] = estudiante_id
    if carrera_id is not None:
        extra += " AND m.carrera_id = :carrera_id"
        params["carrera_id"] = carrera_id
    if periodo_academico_id is not None:
        extra += " AND m.periodo_academico_id = :periodo_academico_id"
        params["periodo_academico_id"] = periodo_academico_id
    if tipo_inscripcion:
        extra += " AND m.tipo_inscripcion = :tipo_inscripcion"
        params["tipo_inscripcion"] = tipo_inscripcion.upper()

    total = db.execute(
        text(f"""
            SELECT COUNT(*) FROM sgetecba.matriculaciones m
            WHERE m.eliminado_en IS NULL{extra}
        """),
        params,
    ).scalar() or 0

    params["offset"] = (page - 1) * page_size
    params["limit"] = page_size

    rows = db.execute(
        text(f"{_SELECT_MATRICULA}{extra} ORDER BY m.fecha_matricula DESC, m.id DESC OFFSET :offset LIMIT :limit"),
        params,
    ).mappings().all()

    return PaginatedResponse(
        items=[_to_read(dict(r)) for r in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total, total_pages=ceil(total / page_size) if total else 0),
    )


# ── GET /matriculas/{id} ───────────────────────────────────────────────────────
@router.get("/{matricula_id}", response_model=MatriculaRead)
def obtener_matricula(
    matricula_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> MatriculaRead:
    row = db.execute(
        text(f"{_SELECT_MATRICULA} AND m.id = :id"),
        {"id": matricula_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Matrícula no encontrada.")
    return _to_read(dict(row))


# ── POST /matriculas ───────────────────────────────────────────────────────────
@router.post("", response_model=MatriculaRead, status_code=status.HTTP_201_CREATED)
def crear_matricula(
    data: MatriculaCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> MatriculaRead:
    for tabla, campo_id, label in [
        ("estudiantes", data.estudiante_id, "Estudiante"),
        ("carreras", data.carrera_id, "Carrera"),
        ("periodos_academicos", data.periodo_academico_id, "Período académico"),
    ]:
        existe = db.execute(
            text(f"SELECT id FROM sgetecba.{tabla} WHERE id = :id AND eliminado_en IS NULL"),
            {"id": campo_id},
        ).first()
        if not existe:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{label} no encontrado.")

    try:
        new_id = db.execute(
            text("""
                INSERT INTO sgetecba.matriculaciones
                    (estudiante_id, carrera_id, periodo_academico_id, tipo_inscripcion,
                     plan_pago_id, estado_pago_id, turno_id, grupo_id,
                     fecha_matricula, observacion, activo, creado_en, actualizado_en)
                VALUES
                    (:estudiante_id, :carrera_id, :periodo_academico_id, :tipo_inscripcion,
                     :plan_pago_id, :estado_pago_id, :turno_id, :grupo_id,
                     COALESCE(:fecha_matricula, CURRENT_DATE), :observacion, true, NOW(), NOW())
                RETURNING id
            """),
            {
                "estudiante_id": data.estudiante_id,
                "carrera_id": data.carrera_id,
                "periodo_academico_id": data.periodo_academico_id,
                "tipo_inscripcion": data.tipo_inscripcion,
                "plan_pago_id": data.plan_pago_id,
                "estado_pago_id": data.estado_pago_id,
                "turno_id": data.turno_id,
                "grupo_id": data.grupo_id,
                "fecha_matricula": data.fecha_matricula,
                "observacion": data.observacion,
            },
        ).scalar_one()
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if "uq_matricula_activa" in str(exc.orig):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="El alumno ya tiene una matrícula activa en esa carrera y período.",
            )
        raise

    row = db.execute(text(f"{_SELECT_MATRICULA} AND m.id = :id"), {"id": new_id}).mappings().first()
    emit_entity_event(
        entity="matricula", action="created", record_id=new_id,
        user_id=current_user["user_id"], module="matriculas",
        payload={"estudiante_id": data.estudiante_id, "carrera_id": data.carrera_id, "periodo_academico_id": data.periodo_academico_id},
        related_modules=["dashboard"], allowed_role_codes=ACADEMIC_ROLE_CODES,
    )
    return _to_read(dict(row))


# ── PUT /matriculas/{id} ───────────────────────────────────────────────────────
@router.put("/{matricula_id}", response_model=MatriculaRead)
def actualizar_matricula(
    matricula_id: int,
    data: MatriculaUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> MatriculaRead:
    existente = db.execute(
        text("SELECT id FROM sgetecba.matriculaciones WHERE id = :id AND eliminado_en IS NULL"),
        {"id": matricula_id},
    ).first()
    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Matrícula no encontrada.")

    campos = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    if not campos:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Sin campos para actualizar.")

    set_clause = ", ".join(f"{k} = :{k}" for k in campos)
    campos["id"] = matricula_id
    db.execute(
        text(f"UPDATE sgetecba.matriculaciones SET {set_clause}, actualizado_en = NOW() WHERE id = :id"),
        campos,
    )
    db.commit()
    emit_entity_event(
        entity="matricula", action="updated", record_id=matricula_id,
        user_id=current_user["user_id"], module="matriculas",
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )
    row = db.execute(text(f"{_SELECT_MATRICULA} AND m.id = :id"), {"id": matricula_id}).mappings().first()
    return _to_read(dict(row))


# ── DELETE /matriculas/{id} ────────────────────────────────────────────────────
@router.delete("/{matricula_id}", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_matricula(
    matricula_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_roles(*ACADEMIC_WRITE_ROLES)),
) -> None:
    existente = db.execute(
        text("SELECT id FROM sgetecba.matriculaciones WHERE id = :id AND eliminado_en IS NULL"),
        {"id": matricula_id},
    ).first()
    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Matrícula no encontrada.")

    db.execute(
        text("UPDATE sgetecba.matriculaciones SET eliminado_en = NOW(), activo = false, actualizado_en = NOW() WHERE id = :id"),
        {"id": matricula_id},
    )
    db.commit()
    emit_entity_event(
        entity="matricula", action="deleted", record_id=matricula_id,
        user_id=current_user["user_id"], module="matriculas",
        allowed_role_codes=ACADEMIC_ROLE_CODES,
    )


# ── GET /matriculas/catalogos/planes-pago ─────────────────────────────────────
@router.get("/catalogos/planes-pago")
def get_planes_pago(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> list[dict]:
    rows = db.execute(
        text("SELECT id, codigo, nombre FROM sgetecba.planes_pago WHERE activo = true ORDER BY id")
    ).mappings().all()
    return [dict(r) for r in rows]


@router.get("/catalogos/estados-pago")
def get_estados_pago(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> list[dict]:
    rows = db.execute(
        text("SELECT id, codigo, nombre FROM sgetecba.estados_pago WHERE activo = true ORDER BY id")
    ).mappings().all()
    return [dict(r) for r in rows]


# ── GET /matriculas/{id}/inscripciones ─────────────────────────────────────────
@router.get("/{matricula_id}/inscripciones", response_model=list[InscripcionDeMatriculaRead])
def listar_inscripciones_de_matricula(
    matricula_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ACADEMIC_READ_ROLES)),
) -> list[InscripcionDeMatriculaRead]:
    existente = db.execute(
        text("SELECT id FROM sgetecba.matriculaciones WHERE id = :id AND eliminado_en IS NULL"),
        {"id": matricula_id},
    ).first()
    if not existente:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Matrícula no encontrada.")

    rows = db.execute(
        text("""
            SELECT i.id  AS inscripcion_id,
                   i.oferta_asignatura_id,
                   a.nombre AS asignatura_nombre,
                   ei.nombre AS estado_inscripcion,
                   i.fecha_inscripcion,
                   i.activo
            FROM sgetecba.inscripciones i
            JOIN sgetecba.ofertas_asignaturas oa ON oa.id = i.oferta_asignatura_id
            JOIN sgetecba.asignaturas a ON a.id = oa.asignatura_id
            LEFT JOIN sgetecba.estados_inscripcion ei ON ei.id = i.estado_inscripcion_id
            WHERE i.matriculacion_id = :mid AND i.eliminado_en IS NULL
            ORDER BY a.nombre
        """),
        {"mid": matricula_id},
    ).mappings().all()
    return [InscripcionDeMatriculaRead(**dict(r)) for r in rows]
