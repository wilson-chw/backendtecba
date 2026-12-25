from __future__ import annotations

from app.core.config import get_settings
from app.realtime.broker import realtime_broker
from app.realtime.event_store import persist_event
from app.realtime.schemas import RealtimeEvent, build_realtime_event

ROLE_ADMIN               = "ADMIN"
ROLE_ASISTENTE_ACADEMICO = "ASISTENTE_ACADEMICO"
ROLE_DOCENTE             = "DOCENTE"
ROLE_DIRECCION           = "DIRECCION"

ACADEMIC_ROLE_CODES    = [ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO, ROLE_DIRECCION]
ATTENDANCE_ROLE_CODES  = [ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO, ROLE_DOCENTE, ROLE_DIRECCION]
IMPORT_ROLE_CODES      = [ROLE_ADMIN, ROLE_ASISTENTE_ACADEMICO, ROLE_DIRECCION]


def emit_realtime_event(event: RealtimeEvent) -> None:
    if get_settings().realtime_mode == "disabled":
        return
    persist_event(event)
    realtime_broker.publish(event)


def emit_entity_event(
    *,
    entity: str,
    action: str,
    record_id: int | str,
    user_id: int | str,
    module: str,
    payload: dict | None = None,
    related_modules: list[str] | None = None,
    allowed_role_codes: list[str] | None = None,
) -> None:
    if get_settings().realtime_mode == "disabled":
        return
    event = build_realtime_event(
        entity=entity,
        action=action,
        record_id=record_id,
        user_id=user_id,
        module=module,
        payload=payload,
        related_modules=related_modules,
        allowed_role_codes=allowed_role_codes,
    )
    persist_event(event)
    realtime_broker.publish(event)
