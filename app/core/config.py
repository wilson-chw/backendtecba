from functools import lru_cache
from typing import List

from pydantic import Field, computed_field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_JWT_SECRET_PLACEHOLDERS = {
    "",
    "cambiar_esto_por_una_clave_segura",
    "changeme",
    "default",
}


class Settings(BaseSettings):
    app_name: str = Field(default="Sistema SGE TECBA", alias="APP_NAME")
    app_env: str = Field(default="development", alias="APP_ENV")
    app_debug: bool = Field(default=True, alias="APP_DEBUG")

    db_host: str = Field(default="localhost", alias="DB_HOST")
    db_port: int = Field(default=5432, alias="DB_PORT")
    db_name: str = Field(default="SGE_TECBA", alias="DB_NAME")
    db_user: str = Field(default="postgres", alias="DB_USER")
    db_password: str = Field(default="", alias="DB_PASSWORD")
    db_schema: str = Field(default="public", alias="DB_SCHEMA")

    database_url: str | None = Field(default=None, alias="DATABASE_URL")

    jwt_secret_key: str = Field(default="", alias="JWT_SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_access_token_expire_minutes: int = Field(default=120, alias="JWT_ACCESS_TOKEN_EXPIRE_MINUTES")

    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
        alias="CORS_ORIGINS",
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def sqlalchemy_database_uri(self) -> str:
        if self.database_url and "TU_PASSWORD" not in self.database_url and "CAMBIAR_AQUI" not in self.database_url:
            raw_url = self.database_url.strip()
            if raw_url.startswith("postgres://"):
                return raw_url.replace("postgres://", "postgresql+psycopg://", 1)
            if raw_url.startswith("postgresql://") and not raw_url.startswith("postgresql+"):
                return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)
            return raw_url
        password_part = f":{self.db_password}" if self.db_password else ""
        return f"postgresql+psycopg://{self.db_user}{password_part}@{self.db_host}:{self.db_port}/{self.db_name}"

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @model_validator(mode="after")
    def validate_security_settings(self) -> "Settings":
        secret = self.jwt_secret_key.strip()
        if secret.casefold() in _JWT_SECRET_PLACEHOLDERS:
            raise ValueError("JWT_SECRET_KEY debe definirse con un valor no vacío y distinto al placeholder inseguro.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
