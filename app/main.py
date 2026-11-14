# C:\work mio\sgetecba\backend\app\main.py

import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1.api import api_router
from app.core.config import get_settings
from app.core.database import engine, get_db
from app.middleware.auditoria import AuditoriaMiddleware

logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(message)s")
logger = logging.getLogger("sgetecba")

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Detectar si la conexión es Local o a Servidor en la Nube
    db_uri_lower = settings.sqlalchemy_database_uri.lower()
    if "127.0.0.1" in db_uri_lower or "localhost" in db_uri_lower:
        tipo_db = "🏠 BASE DE DATOS LOCAL (Tu equipo)"
        es_local = True
    elif "railway" in db_uri_lower or "switchyard" in db_uri_lower or "rlwy.net" in db_uri_lower:
        tipo_db = "☁️ BASE DE DATOS SERVIDOR (Railway en la Nube)"
        es_local = False
    else:
        tipo_db = f"🌐 BASE DE DATOS SERVIDOR ({settings.db_host})"
        es_local = False

    # Logs informativos al iniciar el backend
    logger.info("======================================================")
    logger.info("🚀 SISTEMA SGE TECBA - INICIANDO BACKEND")
    logger.info(f"📌 Entorno: {settings.app_env.upper()} | Debug: {settings.app_debug}")
    logger.info(f"📍 Destino BD: {tipo_db}")
    logger.info(f"📌 Esquema DB configurado: {settings.db_schema}")
    logger.info(f"📌 CORS Orígenes: {settings.cors_origins_list}")

    # Prueba de conexión a la base de datos al arrancar
    try:
        with engine.connect() as conn:
            res = conn.execute(text("SELECT current_database(), current_schema(), version()")).fetchone()
            if res:
                db_name, curr_schema, ver_str = res[0], res[1], res[2]
                logger.info(f"✅ Conexión EXITOSA a {tipo_db} -> BD: '{db_name}', Esquema activo: '{curr_schema}'")
                logger.info(f"ℹ️ Motor: {ver_str.split()[0]} {ver_str.split()[1]}")

            # Verificar conteo de tablas básicas
            try:
                roles_count = conn.execute(text(f"SELECT COUNT(*) FROM {settings.db_schema}.roles")).scalar()
                users_count = conn.execute(text(f"SELECT COUNT(*) FROM {settings.db_schema}.usuarios")).scalar()
                logger.info(f"📊 Estado de datos: {roles_count} roles, {users_count} usuarios en '{settings.db_schema}'.")
            except Exception as e_tables:
                logger.warning(f"⚠️ Las tablas de '{settings.db_schema}' aún no están creadas o no son accesibles: {e_tables}")
    except Exception as exc:
        logger.error(f"❌ ERROR al conectar con la Base de Datos ({tipo_db}): {exc}")
    logger.info("======================================================")

    yield

    logger.info("🛑 Deteniendo backend Sistema SGE TECBA.")


app = FastAPI(
    title=settings.app_name,
    debug=settings.app_debug,
    version="0.1.0",
    description="API base del Sistema de Gestion Estudiantil TECBA.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_origin_regex=r"https:\/\/.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(AuditoriaMiddleware)


@app.get("/")
def root() -> dict[str, str]:
    return {
        "status": "online",
        "app_name": settings.app_name,
        "environment": settings.app_env,
        "version": "0.1.0",
        "docs_url": "/docs",
        "health_check": "/health",
        "test_db": "/api/v1/test-db",
        "message": "Backend de Sistema SGE TECBA operativo en Railway.",
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "app_name": settings.app_name,
        "environment": settings.app_env,
    }


@app.get("/api/v1/test-db")
def test_db(db: Session = Depends(get_db)) -> dict:
    try:
        row = db.execute(text("SELECT current_database(), current_schema(), version()")).fetchone()
        if not row:
            raise HTTPException(status_code=500, detail="No se obtuvo respuesta de la base de datos.")
        db_name, schema_name, ver = row[0], row[1], row[2]

        roles_count = 0
        usuarios_count = 0
        try:
            roles_count = db.execute(text(f"SELECT COUNT(*) FROM {settings.db_schema}.roles")).scalar() or 0
            usuarios_count = db.execute(text(f"SELECT COUNT(*) FROM {settings.db_schema}.usuarios")).scalar() or 0
        except Exception:
            pass

        db_uri_lower = settings.sqlalchemy_database_uri.lower()
        if "127.0.0.1" in db_uri_lower or "localhost" in db_uri_lower:
            tipo_db = "Base de Datos Local (127.0.0.1)"
        elif "railway" in db_uri_lower or "switchyard" in db_uri_lower or "rlwy.net" in db_uri_lower:
            tipo_db = "Servidor en la Nube (Railway)"
        else:
            tipo_db = f"Servidor Remoto ({settings.db_host})"

        return {
            "status": "ok",
            "tipo_conexion": tipo_db,
            "database": db_name,
            "schema": schema_name,
            "version": ver.split(",")[0],
            "tablas_detectadas": {
                "roles": roles_count,
                "usuarios": usuarios_count,
            },
            "message": "Conexion exitosa a PostgreSQL con SQLAlchemy + psycopg.",
        }
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"No se pudo conectar a PostgreSQL: {str(exc)}",
        ) from exc


app.include_router(api_router, prefix="/api/v1")

_uploads_dir = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "uploads"))
os.makedirs(_uploads_dir, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=_uploads_dir), name="uploads")
