from pydantic import BaseModel, Field


class ParametroInstitucionalRead(BaseModel):
    id: int
    clave: str
    valor: str
    tipo: str
    descripcion: str | None
    modificable: bool


class ParametroInstitucionalUpdate(BaseModel):
    valor: str = Field(min_length=1, max_length=500)
