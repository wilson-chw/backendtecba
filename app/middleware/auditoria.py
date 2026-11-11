import json
import jwt
from jwt import InvalidTokenError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import SessionLocal

settings = get_settings()

METODOS_AUDITADOS = {"POST", "PUT", "PATCH", "DELETE"}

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


def _resolver_modulo(path: str) -> tuple[str, str]:
    for prefijo, modulo, tabla in _URL_A_MODULO:
        if path.startswith(prefijo):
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
    partes = [p for p in path.split("/") if p]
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


class AuditoriaMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)

        if request.method not in METODOS_AUDITADOS:
            return response

        if response.status_code >= 400:
            return response

        path = request.url.path
        modulo, tabla = _resolver_modulo(path)

        if modulo == "desconocido":
            return response

        usuario_id = _extraer_usuario_id(request)
        registro_id = _extraer_registro_id(path)
        accion = _accion(request.method, path)
        ip = request.client.host if request.client else None
        agente = request.headers.get("user-agent")

        try:
            db = SessionLocal()
            db.execute(text("""
                INSERT INTO sgetecba.auditoria_logs
                    (usuario_id, accion, modulo, nombre_tabla,
                     registro_id, direccion_ip, agente_usuario)
                VALUES
                    (:uid, :accion, :modulo, :tabla,
                     :registro_id, :ip, :agente)
            """), {
                "uid":         usuario_id,
                "accion":      accion,
                "modulo":      modulo,
                "tabla":       tabla,
                "registro_id": registro_id,
                "ip":          ip,
                "agente":      agente,
            })
            db.commit()
        except Exception:
            pass
        finally:
            db.close()

        return response