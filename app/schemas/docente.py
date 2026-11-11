from datetime import date, time
from typing import Optional

from pydantic import BaseModel, ConfigDict, field_validator


class AsignaturaDocente(BaseModel):
    asignacion_id: int
    oferta_id: int
    asignatura_id: int
    asignatura_nombre: str
    carrera_nombre: str
    periodo_nombre: str
    fecha_inicio: Optional[date] = None
    fecha_fin: Optional[date] = None
    turno_nombre: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class OfertaDisponible(BaseModel):
    oferta_id: int
    asignatura_nombre: str
    carrera_nombre: str
    periodo_nombre: Optional[str] = None
    fecha_inicio: Optional[date] = None
    fecha_fin: Optional[date] = None
    turno_nombre: Optional[str] = None
    nivel_nombre: Optional[str] = None
    grupo_nombre: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class HorarioClaseCreate(BaseModel):
    dia_semana: int
    hora_inicio: time
    hora_fin: time

    @field_validator("dia_semana")
    @classmethod
    def dia_valido(cls, v: int) -> int:
        if v not in range(1, 8):
            raise ValueError("dia_semana debe estar entre 1 (lunes) y 7 (domingo).")
        return v

    @field_validator("hora_fin")
    @classmethod
    def hora_fin_posterior(cls, v: time, info) -> time:
        hora_inicio = info.data.get("hora_inicio")
        if hora_inicio and v <= hora_inicio:
            raise ValueError("hora_fin debe ser posterior a hora_inicio.")
        return v


class HorarioOfertaCreate(BaseModel):
    oferta_asignatura_id: int
    horarios: list[HorarioClaseCreate]


class HorarioClaseOut(BaseModel):
    id: int
    dia_semana: int
    hora_inicio: time
    hora_fin: time

    model_config = ConfigDict(from_attributes=True)


class SesionOut(BaseModel):
    id: int
    fecha_clase: date
    estado_sesion: str

    model_config = ConfigDict(from_attributes=True)


class HorarioOfertaOut(BaseModel):
    oferta_asignatura_id: int
    asignatura_nombre: str
    carrera_nombre: str
    horarios: list[HorarioClaseOut]
    sesiones: list[SesionOut]

    model_config = ConfigDict(from_attributes=True)