from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str
    password: str


class UserSummary(BaseModel):
    id: int | str
    usuario_login: str
    nombre_completo: str
    role_id: int | str | None = None
    rol_codigo: str | None = None
    rol_nombre: str | None = None
    permisos: list[str] = Field(default_factory=list)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserSummary


class MiPerfilRead(BaseModel):
    id: int
    nombre_usuario: str
    nombre_completo: str
    correo: str | None = None
    activo: bool = True
    rol_codigo: str | None = None
    rol_nombre: str | None = None


class MiPerfilUpdate(BaseModel):
    nombre_usuario: str | None = Field(default=None, min_length=3, max_length=50)
    nombre_completo: str | None = Field(default=None, min_length=1, max_length=200)
    correo: str | None = Field(default=None, max_length=254)


class MiPasswordUpdate(BaseModel):
    password_actual: str = Field(min_length=1)
    password_nueva: str = Field(min_length=4, max_length=128)
