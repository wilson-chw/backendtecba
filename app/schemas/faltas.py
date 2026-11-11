from datetime import date, datetime

from pydantic import BaseModel


class FaltaRead(BaseModel):
    id: int
    detalle_asistencia_id: int
    estudiante_id: int
    estudiante_nombre: str
    cedula_identidad: str | None
    inscripcion_id: int
    fecha_falta: date
    justificado: bool
    detalle_justificacion: str | None
    observacion: str | None
    creado_en: datetime
    actualizado_en: datetime
    oferta_asignatura_id: int
    asignatura_nombre: str

    model_config = {"from_attributes": True}


class FaltaJustificarUpdate(BaseModel):
    detalle_justificacion: str
    observacion: str | None = None