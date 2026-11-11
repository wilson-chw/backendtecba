from datetime import date
from pydantic import BaseModel


class AsistenciaCreate(BaseModel):
    sesion_asistencia_id: int
    estudiante_id: int
    estado_asistencia_id: int | None = None
    observacion: str | None = None


class AsistenciaUpdate(BaseModel):
    estado_asistencia_id: int | None = None
    observacion: str | None = None


class AsistenciaDetailRead(BaseModel):
    id: int
    sesion_asistencia_id: int
    fecha: date
    estudiante_id: int
    estudiante_nombre: str
    cedula_identidad: str | None = None
    oferta_asignatura_id: int
    asignatura_nombre: str
    estado_asistencia_id: int | None = None
    estado_asistencia: str | None = None
    observacion: str | None = None


class EstadoAsistenciaRead(BaseModel):
    id: int
    nombre: str