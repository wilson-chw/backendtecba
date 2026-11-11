from pydantic import BaseModel, ConfigDict, Field


class FacultadRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo: str
    nombre: str
    descripcion: str | None = None
    activo: bool = True


class FacultadCreate(BaseModel):
    codigo: str = Field(min_length=1, max_length=20)
    nombre: str = Field(min_length=1, max_length=180)
    descripcion: str | None = None


class FacultadUpdate(BaseModel):
    codigo: str | None = Field(default=None, min_length=1, max_length=20)
    nombre: str | None = Field(default=None, min_length=1, max_length=180)
    descripcion: str | None = None
    activo: bool | None = None


class EstudianteFacultadRead(BaseModel):
    id: int
    estudiante_id: int
    facultad_id: int
    facultad_codigo: str
    facultad_nombre: str
    activo: bool


class EstudianteFacultadCreate(BaseModel):
    facultad_id: int
