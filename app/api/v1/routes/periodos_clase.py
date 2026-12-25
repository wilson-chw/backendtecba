from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import require_roles
from app.core.roles import ADMIN_ONLY, CATALOG_READ_ROLES
from app.models.entities import PeriodoClase, Turno

router = APIRouter()


class TurnoRead(BaseModel):
    id: int
    codigo: str
    nombre: str
    activo: bool
    model_config = {"from_attributes": True}


class PeriodoClaseRead(BaseModel):
    id: int
    codigo: str
    nombre: str
    turno_id: int
    turno_nombre: str | None = None
    es_modular: bool
    hora_inicio: str
    hora_fin: str
    activo: bool

    model_config = {"from_attributes": True}


class PeriodoClaseCreate(BaseModel):
    codigo: str
    nombre: str
    turno_id: int
    es_modular: bool = False
    hora_inicio: str  # "HH:MM"
    hora_fin: str     # "HH:MM"


class PeriodoClaseUpdate(BaseModel):
    nombre: str | None = None
    codigo: str | None = None
    hora_inicio: str | None = None
    hora_fin: str | None = None
    turno_id: int | None = None
    es_modular: bool | None = None
    activo: bool | None = None


def _to_read(p: PeriodoClase) -> PeriodoClaseRead:
    return PeriodoClaseRead(
        id=p.id,
        codigo=p.codigo,
        nombre=p.nombre,
        turno_id=p.turno_id,
        turno_nombre=p.turno.nombre if p.turno else None,
        es_modular=p.es_modular,
        hora_inicio=str(p.hora_inicio)[:5],
        hora_fin=str(p.hora_fin)[:5],
        activo=p.activo,
    )


# ── Turnos ────────────────────────────────────────────────────────────────────

@router.get("/turnos", response_model=list[TurnoRead], summary="Listar turnos")
def listar_turnos(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CATALOG_READ_ROLES)),
) -> list[TurnoRead]:
    return db.query(Turno).filter(Turno.activo == True).order_by(Turno.id).all()


# ── Bloques horarios (periodos_clase) ─────────────────────────────────────────

@router.get("", response_model=list[PeriodoClaseRead], summary="Listar bloques horarios")
def listar_periodos_clase(
    turno_id: int | None = None,
    es_modular: bool | None = None,
    solo_activos: bool = True,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CATALOG_READ_ROLES)),
) -> list[PeriodoClaseRead]:
    q = db.query(PeriodoClase).options(joinedload(PeriodoClase.turno))
    if solo_activos:
        q = q.filter(PeriodoClase.activo == True)
    if turno_id is not None:
        q = q.filter(PeriodoClase.turno_id == turno_id)
    if es_modular is not None:
        q = q.filter(PeriodoClase.es_modular == es_modular)
    return [_to_read(p) for p in q.order_by(PeriodoClase.turno_id, PeriodoClase.hora_inicio).all()]


@router.get("/todos", response_model=dict, summary="Todos los bloques agrupados por turno")
def periodos_por_turno(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*CATALOG_READ_ROLES)),
) -> dict:
    periodos = (
        db.query(PeriodoClase)
        .options(joinedload(PeriodoClase.turno))
        .order_by(PeriodoClase.turno_id, PeriodoClase.hora_inicio)
        .all()
    )
    grupos: dict[str, list] = {}
    for p in periodos:
        turno_nombre = p.turno.codigo if p.turno else str(p.turno_id)
        if turno_nombre not in grupos:
            grupos[turno_nombre] = []
        grupos[turno_nombre].append(_to_read(p).model_dump())
    return grupos


@router.post("", response_model=PeriodoClaseRead, status_code=201, summary="Crear bloque horario")
def crear_periodo_clase(
    body: PeriodoClaseCreate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
) -> PeriodoClaseRead:
    codigo = body.codigo.strip().upper()
    existe = db.query(PeriodoClase).filter(PeriodoClase.codigo == codigo).first()
    if existe:
        raise HTTPException(status_code=400, detail=f"Ya existe un bloque con código '{codigo}'.")
    turno = db.query(Turno).filter(Turno.id == body.turno_id).first()
    if not turno:
        raise HTTPException(status_code=404, detail="Turno no encontrado.")
    nuevo = PeriodoClase(
        codigo=codigo,
        nombre=body.nombre.strip(),
        turno_id=body.turno_id,
        es_modular=body.es_modular,
        hora_inicio=body.hora_inicio,
        hora_fin=body.hora_fin,
        activo=True,
    )
    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)
    return _to_read(nuevo)


@router.patch("/{periodo_id}", response_model=PeriodoClaseRead, summary="Editar un bloque horario")
def actualizar_periodo_clase(
    periodo_id: int,
    body: PeriodoClaseUpdate,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
) -> PeriodoClaseRead:
    p = db.query(PeriodoClase).filter(PeriodoClase.id == periodo_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Bloque horario no encontrado.")
    if body.codigo is not None:
        p.codigo = body.codigo.strip().upper()
    if body.nombre is not None:
        p.nombre = body.nombre
    if body.turno_id is not None:
        p.turno_id = body.turno_id
    if body.es_modular is not None:
        p.es_modular = body.es_modular
    if body.hora_inicio is not None:
        p.hora_inicio = body.hora_inicio
    if body.hora_fin is not None:
        p.hora_fin = body.hora_fin
    if body.activo is not None:
        p.activo = body.activo
    db.commit()
    db.refresh(p)
    return _to_read(p)


@router.delete("/{periodo_id}", status_code=204, summary="Desactivar un bloque horario")
def eliminar_periodo_clase(
    periodo_id: int,
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(*ADMIN_ONLY)),
) -> None:
    p = db.query(PeriodoClase).filter(PeriodoClase.id == periodo_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Bloque horario no encontrado.")
    p.activo = False
    db.commit()
