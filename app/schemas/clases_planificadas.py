# C:\work mio\sgetecba\backend\app\schemas\clases_planificadas.py

from datetime import date, time
from typing import Optional
from pydantic import BaseModel, field_validator

ESTADOS_VALIDOS = {"PROGRAMADA", "EJECUTADA", "CANCELADA", "POSTERGADA"}


class ClasePlanificadaCreate(BaseModel):
    oferta_asignatura_id: int
    asignacion_docente_id: Optional[int] = None
    fecha_planificada: date
    hora_inicio: time
    hora_fin: time
    observacion: Optional[str] = None

    @field_validator("hora_fin")
    @classmethod
    def hora_fin_mayor(cls, v, info):
        hi = info.data.get("hora_inicio")
        if hi and v <= hi:
            raise ValueError("hora_fin debe ser mayor que hora_inicio")
        return v


class ClasePlanificadaEstadoUpdate(BaseModel):
    estado: str
    observacion: Optional[str] = None

    @field_validator("estado")
    @classmethod
    def estado_valido(cls, v):
        if v not in ESTADOS_VALIDOS:
            raise ValueError(f"estado debe ser uno de: {', '.join(sorted(ESTADOS_VALIDOS))}")
        return v


class ClasePlanificadaRead(BaseModel):
    id: int
    oferta_asignatura_id: int
    asignacion_docente_id: Optional[int]
    fecha_planificada: date
    hora_inicio: time
    hora_fin: time
    estado: str
    observacion: Optional[str]
    activo: bool
    asignatura_nombre: Optional[str] = None
    carrera_nombre: Optional[str] = None
    docente_nombre: Optional[str] = None

    model_config = {"from_attributes": True}


class HorarioClaseAdminCreate(BaseModel):
    oferta_asignatura_id: int
    asignacion_docente_id: Optional[int] = None
    # Si es True, el horario se crea sin docente aunque la oferta ya tenga uno.
    sin_docente: bool = False
    dia_semana: int
    hora_inicio: time
    hora_fin: time

    @field_validator("dia_semana")
    @classmethod
    def dia_valido(cls, v):
        if not 1 <= v <= 7:
            raise ValueError("dia_semana debe estar entre 1 (lunes) y 7 (domingo)")
        return v

    @field_validator("hora_fin")
    @classmethod
    def hora_fin_mayor(cls, v, info):
        hi = info.data.get("hora_inicio")
        if hi and v <= hi:
            raise ValueError("hora_fin debe ser mayor que hora_inicio")
        return v


class HorarioClaseAdminUpdate(BaseModel):
    dia_semana: Optional[int] = None
    hora_inicio: Optional[time] = None
    hora_fin: Optional[time] = None
    activo: Optional[bool] = None
    asignacion_docente_id: Optional[int] = None

    @field_validator("dia_semana")
    @classmethod
    def dia_valido(cls, v):
        if v is not None and not 1 <= v <= 7:
            raise ValueError("dia_semana debe estar entre 1 (lunes) y 7 (domingo)")
        return v


class HorarioClaseAdminRead(BaseModel):
    id: int
    oferta_asignatura_id: int
    asignacion_docente_id: Optional[int]
    dia_semana: int
    hora_inicio: time
    hora_fin: time
    activo: bool
    asignatura_nombre: Optional[str] = None
    carrera_nombre: Optional[str] = None
    docente_nombre: Optional[str] = None

    model_config = {"from_attributes": True}


class HorarioSlotSimple(BaseModel):
    id: int
    dia_semana: int
    hora_inicio: str
    hora_fin: str


class OfertaConHorarios(BaseModel):
    oferta_id: int
    asignatura_nombre: str
    carrera_nombre: Optional[str]
    nivel_nombre: Optional[str]
    turno_nombre: Optional[str]
    grupo_nombre: Optional[str]
    docente_id: Optional[int]
    docente_nombre: Optional[str]
    asignacion_docente_id: Optional[int]
    horarios: list[HorarioSlotSimple]