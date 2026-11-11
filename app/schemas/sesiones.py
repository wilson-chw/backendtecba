from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel


EstadoSesion = Literal["PROGRAMADA", "ABIERTA", "CERRADA", "CANCELADA"]


class SesionCreate(BaseModel):
    oferta_asignatura_id: int
    asignacion_docente_id: int | None = None
    fecha_clase: date
    estado_sesion: EstadoSesion = "PROGRAMADA"
    hora_inicio: time | None = None
    hora_fin: time | None = None
    observacion_general: str | None = None


class SesionUpdate(BaseModel):
    asignacion_docente_id: int | None = None
    fecha_clase: date | None = None
    estado_sesion: EstadoSesion | None = None
    hora_inicio: time | None = None
    hora_fin: time | None = None
    observacion_general: str | None = None


class SesionRead(BaseModel):
    id: int
    oferta_asignatura_id: int
    asignacion_docente_id: int | None = None
    fecha_clase: date
    estado_sesion: str | None = None
    hora_inicio: time | None = None
    hora_fin: time | None = None
    observacion_general: str | None = None
    asignatura_nombre: str | None = None
    docente_nombre: str | None = None
    creado_en: datetime
    actualizado_en: datetime


class AlumnoParaSesionRead(BaseModel):
    inscripcion_id: int
    estudiante_id: int
    nombre_completo: str
    cedula_identidad: str | None = None
    codigo_estudiante: str | None = None
    ya_tiene_detalle: bool
    estado_asistencia_id: int | None = None
    estado_asistencia: str | None = None
    detalle_id: int | None = None