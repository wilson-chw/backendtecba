from datetime import date, datetime

from pydantic import BaseModel


class DocenteCreate(BaseModel):
    codigo_docente: str | None = None
    nombres: str
    apellidos: str
    cedula_identidad: str | None = None
    emision_ci: str | None = None
    phone: str | None = None
    correo: str | None = None
    profesion: str | None = None
    nombre_usuario: str | None = None
    password: str | None = None


class DocenteUpdate(BaseModel):
    codigo_docente: str | None = None
    nombres: str | None = None
    apellidos: str | None = None
    cedula_identidad: str | None = None
    emision_ci: str | None = None
    phone: str | None = None
    correo: str | None = None
    profesion: str | None = None
    activo: bool | None = None


class DocenteRead(BaseModel):
    id: int
    codigo_docente: str | None = None
    nombres: str | None = None
    apellidos: str | None = None
    cedula_identidad: str | None = None
    emision_ci: str | None = None
    phone: str | None = None
    correo: str | None = None
    profesion: str | None = None
    activo: bool
    usuario_id: int | None = None
    nombre_usuario: str | None = None
    creado_en: datetime
    actualizado_en: datetime


class AsignacionCreate(BaseModel):
    docente_id: int
    oferta_asignatura_id: int
    fecha_inicio: date | None = None
    fecha_fin: date | None = None


class AsignacionRead(BaseModel):
    id: int
    docente_id: int
    oferta_asignatura_id: int
    activo: bool
    docente_nombre: str | None = None
    asignatura_nombre: str | None = None
    carrera_nombre: str | None = None
    periodo_nombre: str | None = None
    fecha_inicio: date | None = None
    fecha_fin: date | None = None
    creado_en: datetime
    actualizado_en: datetime