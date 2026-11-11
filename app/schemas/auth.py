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
