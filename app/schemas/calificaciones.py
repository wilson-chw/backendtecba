from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


TIPOS_NOTA = Literal["PARCIAL", "FINAL", "RECUPERATORIO", "HABILITACION"]


class CalificacionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    inscripcion_id: int
    tipo_nota: str
    valor: float
    aprobado: bool | None
    registrado_por: int | None
    fecha_registro: date
    observacion: str | None
    activo: bool
    # campos enriquecidos via JOIN
    estudiante_id: int | None = None
    estudiante_nombre: str | None = None
    codigo_estudiante: str | None = None
    asignatura_nombre: str | None = None
    periodo_nombre: str | None = None
    oferta_asignatura_id: int | None = None


class CalificacionCreate(BaseModel):
    inscripcion_id: int
    tipo_nota: TIPOS_NOTA
    valor: float = Field(ge=0, le=100)
    observacion: str | None = None


class CalificacionUpdate(BaseModel):
    valor: float | None = Field(default=None, ge=0, le=100)
    observacion: str | None = None


# ── Estado académico por alumno ────────────────────────────────────────────────

class NotaResumen(BaseModel):
    tipo_nota: str
    valor: float
    aprobado: bool | None


class MateriaAcademica(BaseModel):
    inscripcion_id: int
    oferta_asignatura_id: int
    asignatura_nombre: str
    periodo_nombre: str
    estado_inscripcion: str | None
    notas: list[NotaResumen]
    aprobado_final: bool | None


class EstadoAcademicoResponse(BaseModel):
    estudiante_id: int
    nombre_completo: str
    codigo_estudiante: str | None
    materias: list[MateriaAcademica]
    total_aprobadas: int
    total_reprobadas: int
    total_sin_nota: int


class ResumenOfertaItem(BaseModel):
    inscripcion_id: int
    estudiante_id: int
    nombre_completo: str
    codigo_estudiante: str | None
    calificacion_id: int | None
    tipo_nota: str | None
    valor: float | None
    aprobado: bool | None
    observacion: str | None
