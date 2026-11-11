from datetime import datetime
from pydantic import BaseModel, Field
from app.schemas.common import PageMeta, PaginatedResponse


class UsuarioCreate(BaseModel):
    nombre_usuario: str = Field(min_length=3, max_length=50)
    nombre_completo: str = Field(min_length=1, max_length=200)
    correo: str | None = None
    password: str = Field(min_length=4)
    rol_id: int


class UsuarioUpdate(BaseModel):
    nombre_completo: str | None = Field(default=None, min_length=1, max_length=200)
    correo: str | None = None
    rol_id: int | None = None


class UsuarioActivoUpdate(BaseModel):
    activo: bool


class UsuarioPasswordUpdate(BaseModel):
    password: str = Field(min_length=4)


class UsuarioRead(BaseModel):
    id: int
    nombre_usuario: str
    nombre_completo: str
    correo: str | None = None
    activo: bool
    rol_id: int | None = None
    rol_codigo: str | None = None
    rol_nombre: str | None = None
    creado_en: datetime
    actualizado_en: datetime