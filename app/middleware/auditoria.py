import logging
import re

import jwt
from jwt import InvalidTokenError
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

from app.core.config import get_settings
from app.core.database import SessionLocal

settings = get_settings()
logger = logging.getLogger("sgetecba.auditoria")

METODOS_AUDITADOS = {"POST", "PUT", "PATCH", "DELETE"}
_SAFE_SCHEMA_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_URL_A_MODULO: list[tuple[str, str, str]] = [
    ("/api/v1/estudiantes",          "estudiantes",          "estudiantes"),
    ("/api/v1/matriculaciones",      "matriculaciones",      "inscripciones"),
    ("/api/v1/usuarios",             "usuarios",             "usuarios"),
    ("/api/v1/docentes",             "docentes",             "docentes"),
    ("/api/v1/carreras",             "carreras",             "carreras"),
    ("/api/v1/asignaturas",          "asignaturas",          "asignaturas"),
    ("/api/v1/oferta-asignaturas",   "oferta_asignaturas",   "ofertas_asignaturas"),
    ("/api/v1/periodos-academicos",  "periodos_academicos",  "periodos_academicos"),
    ("/api/v1/sesiones",             "sesiones",             "sesiones_asistencia"),
    ("/api/v1/asistencias",          "asistencias",          "detalle_asistencia"),
    ("/api/v1/clases-planificadas",  "clases_planificadas",  "clases_planificadas"),
    ("/api/v1/horario-clases",       "horario_clases",       "horario_clases"),
    ("/api/v1/faltas",               "faltas",               "faltas"),
    ("/api/v1/abandonos",            "abandonos",            "abandonos"),
]


def _safe_schema() -> str:
    schema = (settings.db_schema or "sgetecba").strip()
    return schema if _SAFE_SCHEMA_RE.match(schema) else "sgetecba"


def _normalizar_path(path: str) -> str:
    """Soporta montaje con prefijo adicional (p. ej. /api/api/v1/... en cPanel)."""
    marker = "/api/v1/"
    index = path.find(marker)
    if index >= 0:
        return path[index:]
    return path


def _resolver_modulo(path: str) -> tuple[str, str | None]:
    normalized = _normalizar_path(path)
    for prefijo, modulo, tabla in _URL_A_MODULO:
        if normalized.startswith(prefijo):
            return modulo, tabla
    return "desconocido", None


def _extraer_usuario_id(request: Request) -> int | None:
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    token = auth.split(" ", 1)[1]
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        return payload.get("user_id")
    except InvalidTokenError:
        return None


def _extraer_registro_id(path: str) -> int | None:
    partes = [p for p in _normalizar_path(path).split("/") if p]
    for p in reversed(partes):
        if p.isdigit():
            return int(p)
    return None


def _accion(method: str, path: str) -> str:
    if method == "POST":
        return "CREAR"
    if method == "PUT":
        return "ACTUALIZAR"
    if method == "PATCH":
        if "/estado" in path:
            return "CAMBIAR_ESTADO"
        return "ACTUALIZAR_PARCIAL"
    if method == "DELETE":
        return "ELIMINAR"
    return method


def _registrar_auditoria(
    *,
    usuario_id: int | None,
    accion: str,
    modulo: str,
    tabla: str | None,
    registro_id: int | None,
    ip: str | None,
    agente: str | None,
) -> None:
    db = SessionLocal()
    try:
        schema = _safe_schema()
        db.execute(
            text(
                f"""
                INSERT INTO {schema}.auditoria_logs
                    (usuario_id, accion, modulo, nombre_tabla,
                     registro_id, direccion_ip, agente_usuario)
                VALUES
                    (:uid, :accion, :modulo, :tabla,
                     :registro_id, :ip, :agente)
                """
            ),
            {
                "uid": usuario_id,
                "accion": accion,
                "modulo": modulo,
                "tabla": tabla,
                "registro_id": registro_id,
                "ip": ip,
                "agente": agente,
            },
        )
        db.commit()
    except Exception as exc:  # noqa: BLE001 - la auditoria no debe romper la operacion principal
        db.rollback()
        logger.warning("No se pudo registrar auditoria (%s): %s", modulo, exc)
    finally:
        db.close()


class AuditoriaMiddleware:
    """Middleware ASGI puro: evita las limitaciones de BaseHTTPMiddleware con streaming."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http" or scope.get("method") not in METODOS_AUDITADOS:
            await self.app(scope, receive, send)
            return

        status_holder = {"status": None}

        async def send_wrapper(message) -> None:
            if message.get("type") == "http.response.start":
                status_holder["status"] = message.get("status")
            await send(message)

        await self.app(scope, receive, send_wrapper)

        status_code = status_holder["status"]
        if status_code is None or status_code >= 400:
            return

        path = scope.get("path", "")
        modulo, tabla = _resolver_modulo(path)
        if modulo == "desconocido":
            return

        request = Request(scope)
        try:
            await run_in_threadpool(
                _registrar_auditoria,
                usuario_id=_extraer_usuario_id(request),
                accion=_accion(request.method, path),
                modulo=modulo,
                tabla=tabla,
                registro_id=_extraer_registro_id(path),
                ip=request.client.host if request.client else None,
                agente=request.headers.get("user-agent"),
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Auditoria omitida (%s): %s", modulo, exc)
