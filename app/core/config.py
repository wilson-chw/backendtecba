from functools import lru_cache
from typing import List
from urllib.parse import quote_plus

from pydantic import Field, computed_field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_JWT_SECRET_PLACEHOLDERS = {
    "",
    "cambiar_esto_por_una_clave_segura",
    "changeme",
    "default",
}

REALTIME_MODES = {"polling", "sse", "disabled"}
REALTIME_EVENT_STORES = {"db", "memory"}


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
    cors_origin_regex: str = Field(default="", alias="CORS_ORIGIN_REGEX")

    # Pool de conexiones PostgreSQL. El total por proceso es pool_size + max_overflow.
    # En hosting compartido con varios procesos LSAPI conviene mantenerlo bajo.
    db_pool_size: int = Field(default=2, ge=1, le=20, alias="DB_POOL_SIZE")
    db_max_overflow: int = Field(default=2, ge=0, le=20, alias="DB_MAX_OVERFLOW")
    db_pool_timeout: int = Field(default=10, ge=1, le=120, alias="DB_POOL_TIMEOUT")
    db_pool_recycle: int = Field(default=1800, ge=60, alias="DB_POOL_RECYCLE")
    db_pool_pre_ping: bool = Field(default=True, alias="DB_POOL_PRE_PING")
    db_connect_timeout: int = Field(default=5, ge=1, le=60, alias="DB_CONNECT_TIMEOUT")

    # Tiempo real configurable: polling incremental (hosting compartido), SSE (VPS/ASGI) o desactivado.
    realtime_mode: str = Field(default="polling", alias="REALTIME_MODE")
    realtime_event_store: str = Field(default="db", alias="REALTIME_EVENT_STORE")
    realtime_event_retention_hours: int = Field(default=24, ge=1, le=168, alias="REALTIME_EVENT_RETENTION_HOURS")
    realtime_poll_max_events: int = Field(default=100, ge=1, le=500, alias="REALTIME_POLL_MAX_EVENTS")
    realtime_poll_scan_limit: int = Field(default=1000, ge=100, le=5000, alias="REALTIME_POLL_SCAN_LIMIT")
    realtime_sse_max_connections: int = Field(default=4, ge=1, le=100, alias="REALTIME_SSE_MAX_CONNECTIONS")
    realtime_sse_max_duration_seconds: int = Field(default=300, ge=30, le=3600, alias="REALTIME_SSE_MAX_DURATION_SECONDS")
    realtime_sse_heartbeat_seconds: int = Field(default=15, ge=5, le=60, alias="REALTIME_SSE_HEARTBEAT_SECONDS")
    realtime_sse_poll_interval_seconds: float = Field(default=2.0, ge=0.5, le=30, alias="REALTIME_SSE_POLL_INTERVAL_SECONDS")
    realtime_allow_query_token: bool = Field(default=False, alias="REALTIME_ALLOW_QUERY_TOKEN")

    # Habilita información detallada de diagnóstico solo cuando se solicita explícitamente.
    diagnostics_enabled: bool = Field(default=False, alias="DIAGNOSTICS_ENABLED")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("realtime_mode")
    @classmethod
    def validate_realtime_mode(cls, value: str) -> str:
        normalized = (value or "").strip().lower()
        if normalized not in REALTIME_MODES:
            raise ValueError(f"REALTIME_MODE debe ser uno de: {', '.join(sorted(REALTIME_MODES))}.")
        return normalized

    @field_validator("realtime_event_store")
    @classmethod
    def validate_realtime_event_store(cls, value: str) -> str:
        normalized = (value or "").strip().lower()
        if normalized not in REALTIME_EVENT_STORES:
            raise ValueError(f"REALTIME_EVENT_STORE debe ser uno de: {', '.join(sorted(REALTIME_EVENT_STORES))}.")
        return normalized

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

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
        password_part = f":{self._encode_uri_component(self.db_password)}" if self.db_password else ""
        user_part = self._encode_uri_component(self.db_user)
        return f"postgresql+psycopg://{user_part}{password_part}@{self.db_host}:{self.db_port}/{self.db_name}"

    @staticmethod
    def _encode_uri_component(value: str) -> str:
        # quote_plus codifica los caracteres especiales de la contraseña (p. ej. @ / # ? % +).
        # SQLAlchemy decodifica el userinfo con unquote (no unquote_plus); por eso el espacio
        # codificado como '+' por quote_plus se normaliza a %20 para conservar el valor exacto.
        return quote_plus(value, safe="").replace("+", "%20")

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
