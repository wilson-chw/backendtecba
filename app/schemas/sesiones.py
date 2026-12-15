from datetime import date, datetime, time
from typing import Literal

from pydantic import BaseModel


EstadoSesion = Literal["PROGRAMADA", "ABIERTA", "PENDIENTE_CONFIRMACION", "CONFIRMADA", "CONFIRMADA_SIN_DOCENTE", "CERRADA", "CANCELADA"]


class SesionCreate(BaseModel):
    oferta_asignatura_id: int
    asignacion_docente_id: int | None = None
    fecha_clase: date
    estado_sesion: str = "PROGRAMADA"
    hora_inicio: time | None = None
    hora_fin: time | None = None
    observacion_general: str | None = None


class SesionUpdate(BaseModel):
    asignacion_docente_id: int | None = None
    fecha_clase: date | None = None
    estado_sesion: str | None = None
    hora_inicio: time | None = None
    hora_fin: time | None = None
    observacion_general: str | None = None
    docente_asistio: bool | None = None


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
    carrera_id: int | None = None
    carrera_nombre: str | None = None
    periodo_academico_id: int | None = None
    periodo_nombre: str | None = None
    grupo_codigo: str | None = None
    turno_nombre: str | None = None
    docente_asistio: bool = True
    verificado_por: int | None = None
    verificado_por_nombre: str | None = None
    verificado_en: datetime | None = None
    conteo_presentes: int = 0
    conteo_faltas: int = 0
    conteo_retrasos: int = 0
    conteo_licencias: int = 0
    creado_por: int | None = None
    creado_por_nombre: str | None = None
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
    tiene_licencia: bool = False
    licencia_motivo: str | None = None
    observacion: str | None = None
    estado_estudiante_codigo: str | None = None
    estado_estudiante_nombre: str | None = None
    modificado_por_asistente: bool = False
    estado_original_docente_id: int | None = None
    estado_original_docente: str | None = None


# ── Payloads para Toma de Asistencia Rápida y Confirmación ──

class TomaAsistenciaDocenteItem(BaseModel):
    inscripcion_id: int
    estudiante_id: int
    estado_asistencia_id: int  # 1: PRESENTE, 2: AUSENTE/FALTA
    observacion: str | None = None


class GuardarAsistenciaDocentePayload(BaseModel):
    items: list[TomaAsistenciaDocenteItem]
    observacion_general: str | None = None


class RectificacionAsistenteItem(BaseModel):
    inscripcion_id: int
    estudiante_id: int
    nuevo_estado_id: int  # 1: PRESENTE, 2: AUSENTE, 3: TARDANZA/RETRASO, 4: JUSTIFICADO
    observacion: str | None = None


class ConfirmarAsistenciaAsistentePayload(BaseModel):
    docente_asistio: bool = True
    observacion_asistente: str | None = None
    rectificaciones: list[RectificacionAsistenteItem] = []


# ── Licencias / Permisos Estudiantiles ──

class LicenciaCreate(BaseModel):
    estudiante_id: int
    fecha_inicio: date
    fecha_fin: date
    motivo: str
    documento_adjunto: str | None = None
    estado_anterior_id: int | None = None
    actualizar_estado: bool = False


class LicenciaUpdate(BaseModel):
    fecha_inicio: date
    fecha_fin: date
    motivo: str | None = None


class LicenciaRead(BaseModel):
    id: int
    estudiante_id: int
    estudiante_nombre: str
    cedula_identidad: str | None = None
    fecha_inicio: date
    fecha_fin: date
    motivo: str
    documento_adjunto: str | None = None
    activo: bool
    registrado_por: int | None = None
    registrado_por_nombre: str | None = None
    estado_anterior_id: int | None = None
    creado_en: datetime
