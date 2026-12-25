# C:\work mio\sgetecba\backend\app\main.py

import asyncio
import logging
import os
import re
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1.api import api_router
from app.core.config import get_settings
from app.core.database import engine, get_db
from app.core.deps import require_roles
from app.core.roles import ROLE_ADMIN
from app.middleware.auditoria import AuditoriaMiddleware

logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(message)s")
logger = logging.getLogger("sgetecba")

settings = get_settings()
_SAFE_SCHEMA_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _safe_schema() -> str:
    schema = (settings.db_schema or "sgetecba").strip()
    return schema if _SAFE_SCHEMA_RE.match(schema) else "sgetecba"


def _log_database_startup_status() -> None:
    db_uri_lower = settings.sqlalchemy_database_uri.lower()
    if "127.0.0.1" in db_uri_lower or "localhost" in db_uri_lower:
        tipo_db = "BASE DE DATOS LOCAL"
    elif "railway" in db_uri_lower or "switchyard" in db_uri_lower or "rlwy.net" in db_uri_lower:
        tipo_db = "BASE DE DATOS REMOTA (Railway)"
    else:
        tipo_db = f"BASE DE DATOS SERVIDOR ({settings.db_host})"

    try:
        with engine.connect() as conn:
            res = conn.execute(text("SELECT current_database(), current_schema(), version()")).fetchone()
            if res:
                db_name, curr_schema, ver_str = res[0], res[1], res[2]
                logger.info("Conexion EXITOSA -> BD: '%s', Esquema activo: '%s' (%s)", db_name, curr_schema, tipo_db)
                logger.info("Motor: %s", " ".join(str(ver_str).split()[:2]))
            if settings.app_debug and not settings.is_production:
                try:
                    schema = _safe_schema()
                    roles_count = conn.execute(text(f"SELECT COUNT(*) FROM {schema}.roles")).scalar()
                    users_count = conn.execute(text(f"SELECT COUNT(*) FROM {schema}.usuarios")).scalar()
                    logger.info("Estado de datos: %s roles, %s usuarios en '%s'.", roles_count, users_count, schema)
                except Exception as exc:  # noqa: BLE001 - diagnostico informativo
                    logger.warning("No se pudieron verificar tablas de '%s': %s", settings.db_schema, exc)
    except Exception as exc:  # noqa: BLE001 - el backend debe iniciar aunque la BD no responda aun
        logger.error("Error al conectar con la Base de Datos (%s): %s", tipo_db, exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("SISTEMA SGE TECBA - INICIANDO BACKEND")
    logger.info("Entorno: %s | Debug: %s", settings.app_env.upper(), settings.app_debug and not settings.is_production)
    logger.info("Esquema DB configurado: %s", settings.db_schema)
    logger.info("Tiempo real: modo=%s almacen=%s", settings.realtime_mode, settings.realtime_event_store)
    logger.info("CORS origenes: %s", settings.cors_origins_list)

    # En pruebas unitarias no se consulta la base de datos al arrancar el lifespan.
    if not os.environ.get("PYTEST_CURRENT_TEST") and settings.app_env.strip().lower() != "test":
        await asyncio.to_thread(_log_database_startup_status)

    yield

    logger.info("Deteniendo backend Sistema SGE TECBA.")


app = FastAPI(
    title=settings.app_name,
    debug=settings.app_debug and not settings.is_production,
    version="0.1.0",
    description="API base del Sistema de Gestion Estudiantil TECBA.",
    lifespan=lifespan,
)

cors_kwargs: dict[str, object] = {
    "allow_origins": settings.cors_origins_list,
    "allow_credentials": True,
    "allow_methods": ["*"],
    "allow_headers": ["*"],
}
if settings.cors_origin_regex.strip():
    cors_kwargs["allow_origin_regex"] = settings.cors_origin_regex.strip()
app.add_middleware(CORSMiddleware, **cors_kwargs)
app.add_middleware(AuditoriaMiddleware)


@app.get("/")
def root() -> dict[str, str]:
    return {
        "status": "online",
        "app_name": settings.app_name,
        "environment": settings.app_env,
        "version": "0.1.0",
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "app_name": settings.app_name,
        "environment": settings.app_env,
    }


@app.get("/api/v1/test-db")
def test_db(
    db: Session = Depends(get_db),
    _: dict = Depends(require_roles(ROLE_ADMIN)),
) -> dict:
    try:
        row = db.execute(text("SELECT current_database(), current_schema(), version()")).fetchone()
        if not row:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Base de datos no disponible.")
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Fallo de diagnostico de base de datos")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No se pudo conectar a la base de datos.",
        ) from exc

    if settings.is_production and not settings.diagnostics_enabled:
        return {"status": "ok"}

    db_name, schema_name, ver = row[0], row[1], row[2]
    roles_count = 0
    usuarios_count = 0
    try:
        schema = _safe_schema()
        roles_count = db.execute(text(f"SELECT COUNT(*) FROM {schema}.roles")).scalar() or 0
        usuarios_count = db.execute(text(f"SELECT COUNT(*) FROM {schema}.usuarios")).scalar() or 0
    except Exception as exc:  # noqa: BLE001 - solo diagnostico
        logger.warning("No se pudieron contar tablas de diagnostico: %s", exc)

    return {
        "status": "ok",
        "database": db_name,
        "schema": schema_name,
        "version": str(ver).split(",")[0],
        "tablas_detectadas": {
            "roles": roles_count,
            "usuarios": usuarios_count,
        },
        "message": "Conexion exitosa a PostgreSQL con SQLAlchemy + psycopg.",
    }


app.include_router(api_router, prefix="/api/v1")

_uploads_dir = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "uploads"))
os.makedirs(_uploads_dir, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=_uploads_dir), name="uploads")
