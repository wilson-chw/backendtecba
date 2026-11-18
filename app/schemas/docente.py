from datetime import date, time
from typing import Optional

from pydantic import BaseModel, ConfigDict, field_validator


class HorarioSimple(BaseModel):
    id: int
    dia_semana: int
    hora_inicio: time
    hora_fin: time
    aula: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class AsignaturaDocente(BaseModel):
    asignacion_id: int
    oferta_id: int
    asignatura_id: int
    asignatura_codigo: Optional[str] = None
    asignatura_nombre: str
    carrera_id: Optional[int] = None
    carrera_codigo: Optional[str] = None
    carrera_nombre: str
    facultad_nombre: Optional[str] = None
    periodo_nombre: str
    fecha_inicio: Optional[date] = None
    fecha_fin: Optional[date] = None
    nivel_academico_id: Optional[int] = None
    nivel_nombre: Optional[str] = None
    turno_id: Optional[int] = None
    turno_nombre: Optional[str] = None
    grupo_id: Optional[int] = None
    grupo_nombre: Optional[str] = None
    aula: Optional[str] = None
    total_estudiantes: int = 0
    horarios: list[HorarioSimple] = []

    model_config = ConfigDict(from_attributes=True)


class EstudianteOfertaDocente(BaseModel):
    estudiante_id: int
    cedula_identidad: Optional[str] = None
    codigo_estudiante: Optional[str] = None
    nombre_completo: str
    nombres: Optional[str] = None
    apellido_paterno: Optional[str] = None
    apellido_materno: Optional[str] = None
    correo: Optional[str] = None
    telefono: Optional[str] = None
    estado_estudiante: Optional[str] = None
    estado_inscripcion: Optional[str] = None
    fecha_inscripcion: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class DetalleOfertaDocente(BaseModel):
    oferta_id: int
    asignatura_id: int
    asignatura_codigo: Optional[str] = None
    asignatura_nombre: str
    carrera_id: Optional[int] = None
    carrera_codigo: Optional[str] = None
    carrera_nombre: str
    facultad_nombre: Optional[str] = None
    periodo_nombre: Optional[str] = None
    nivel_nombre: Optional[str] = None
    turno_nombre: Optional[str] = None
    grupo_nombre: Optional[str] = None
    horarios: list[HorarioSimple] = []
    total_estudiantes: int = 0
    estudiantes: list[EstudianteOfertaDocente] = []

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