from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, model_validator


class MotivoAbandonoRead(BaseModel):
    id: int
    codigo: str
    nombre: str
    descripcion: str | None

    model_config = {"from_attributes": True}


class AbandonoCreate(BaseModel):
    estudiante_id: int
    inscripcion_id: int | None = None
    motivo_abandono_id: int | None = None
    fecha_abandono: date
    observacion: str | None = None
    tipo_abandono: Literal["MATERIA", "INSTITUCIONAL"] = "MATERIA"

    @model_validator(mode="after")
    def validar_inscripcion_requerida(self) -> "AbandonoCreate":
        if self.tipo_abandono == "MATERIA" and self.inscripcion_id is None:
            raise ValueError("inscripcion_id es obligatorio cuando tipo_abandono es 'MATERIA'.")
        return self


class AbandonoRead(BaseModel):
    id: int
    estudiante_id: int
    estudiante_nombre: str
    cedula_identidad: str | None
    inscripcion_id: int | None
    motivo_abandono_id: int | None
    motivo_abandono_nombre: str | None
    fecha_abandono: date
    observacion: str | None
    tipo_abandono: str
    activo: bool
    creado_en: datetime

    model_config = {"from_attributes": True}