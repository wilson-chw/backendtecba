"""Almacenamiento incremental de eventos en tiempo real.

En hosting compartido (multiples procesos LSAPI/Passenger) los eventos deben
compartirse entre procesos. El almacen ``db`` persiste cada evento en la tabla
``realtime_eventos`` y permite consultas incrementales por ``id``. El almacen
``memory`` mantiene un buffer en memoria, util para desarrollo y pruebas.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import deque
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.realtime.schemas import RealtimeEvent

logger = logging.getLogger("sgetecba.realtime")

_SAFE_SCHEMA_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_MEMORY_MAX_EVENTS = 500
_memory_lock = threading.Lock()
_memory_events: deque[tuple[int, dict[str, Any]]] = deque(maxlen=_MEMORY_MAX_EVENTS)
_memory_sequence = 0

_breaker_lock = threading.Lock()
_breaker_open_until = 0.0
_breaker_logged_at = 0.0
_BREAKER_COOLDOWN_SECONDS = 60.0
_BREAKER_LOG_INTERVAL_SECONDS = 300.0

_cleanup_lock = threading.Lock()
_last_cleanup_at = 0.0
_CLEANUP_INTERVAL_SECONDS = 600.0

# Serializa el INSERT+COMMIT de eventos entre procesos/threads para que el orden de
# confirmacion coincida con el orden de los id BIGSERIAL y un cursor incremental no
# salte eventos concurrentes que confirmen tarde.
_EVENT_WRITE_LOCK_KEY = 7_357_912_468_135_791


class RealtimeStoreUnavailable(RuntimeError):
    """El almacen persistente de eventos no esta disponible."""


def _schema() -> str:
    schema = (get_settings().db_schema or "sgetecba").strip()
    return schema if _SAFE_SCHEMA_RE.match(schema) else "sgetecba"


def _table() -> str:
    return f"{_schema()}.realtime_eventos"


def _breaker_is_open() -> bool:
    with _breaker_lock:
        return time.monotonic() < _breaker_open_until


def _open_breaker(exc: Exception) -> None:
    global _breaker_open_until, _breaker_logged_at
    now = time.monotonic()
    with _breaker_lock:
        should_log = now - _breaker_logged_at >= _BREAKER_LOG_INTERVAL_SECONDS
        _breaker_open_until = now + _BREAKER_COOLDOWN_SECONDS
        if should_log:
            _breaker_logged_at = now
    if should_log:
        logger.warning(
            "No se pudo acceder a %s; el tiempo real persistente queda pausado %.0f s. "
            "Verifique que la tabla exista y que el usuario de BD tenga permisos suficientes "
            "(backend/sql/20261225_create_realtime_eventos.sql). Causa: %s",
            _table(),
            _BREAKER_COOLDOWN_SECONDS,
            exc.__class__.__name__,
        )


def _parse_timestamp(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return datetime.now(UTC)


def _normalize_event_payload(event: RealtimeEvent) -> dict[str, Any]:
    return {
        "event": event.event,
        "entity": event.entity,
        "action": event.action,
        "record_id": str(event.record_id),
        "payload": event.payload or {},
        "user_id": str(event.user_id),
        "timestamp": event.timestamp,
        "module": event.module,
        "related_modules": list(event.related_modules or []),
    }


def _append_memory(event: RealtimeEvent) -> int:
    global _memory_sequence
    with _memory_lock:
        _memory_sequence += 1
        event_id = _memory_sequence
        stored = _normalize_event_payload(event)
        stored["id"] = event_id
        stored["_allowed_role_codes"] = [code.upper() for code in (event.allowed_role_codes or [])]
        _memory_events.append((event_id, stored))
        return event_id


def _matches_user(
    event: dict[str, Any],
    *,
    role_code: str,
    modules: set[str],
    allowed_role_codes: list[str],
) -> bool:
    role = (role_code or "").upper()
    if allowed_role_codes and role not in {code.upper() for code in allowed_role_codes}:
        return False
    if not modules:
        return True
    event_modules = {str(event.get("module") or "").lower()}
    event_modules.update(str(item).lower() for item in (event.get("related_modules") or []))
    return bool(event_modules & modules)


def _fetch_memory(
    *,
    since_id: int,
    role_code: str,
    modules: set[str],
    limit: int,
) -> tuple[list[dict[str, Any]], int, bool]:
    with _memory_lock:
        snapshot = list(_memory_events)
    matched: list[dict[str, Any]] = []
    last_id = since_id
    for event_id, stored in snapshot:
        if event_id <= since_id:
            continue
        last_id = event_id
        allowed_roles = list(stored.get("_allowed_role_codes") or [])
        if _matches_user(stored, role_code=role_code, modules=modules, allowed_role_codes=allowed_roles):
            clean = {key: value for key, value in stored.items() if not key.startswith("_")}
            matched.append(clean)
        if len(matched) >= limit:
            break
    has_more = bool(snapshot) and snapshot[-1][0] > last_id
    return matched, last_id, has_more


def persist_event(event: RealtimeEvent) -> int | None:
    """Persiste el evento y devuelve su id, o ``None`` si no fue posible."""
    settings = get_settings()
    if settings.realtime_mode == "disabled":
        return None

    if settings.realtime_event_store == "memory":
        return _append_memory(event)

    if _breaker_is_open():
        return None

    db = SessionLocal()
    try:
        db.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": _EVENT_WRITE_LOCK_KEY},
        )
        row = db.execute(
            text(
                f"""
                INSERT INTO {_table()}
                    (event, entity, action, record_id, payload, user_id,
                     occurred_at, module, related_modules, allowed_role_codes)
                VALUES
                    (:event, :entity, :action, :record_id, CAST(:payload AS jsonb), :user_id,
                     :occurred_at, :module, CAST(:related_modules AS text[]), CAST(:allowed_role_codes AS text[]))
                RETURNING id
                """
            ),
            {
                "event": event.event,
                "entity": event.entity,
                "action": event.action,
                "record_id": str(event.record_id),
                "payload": json.dumps(event.payload or {}, ensure_ascii=False),
                "user_id": str(event.user_id),
                "occurred_at": _parse_timestamp(event.timestamp),
                "module": event.module,
                "related_modules": list(event.related_modules or []),
                "allowed_role_codes": [code.upper() for code in (event.allowed_role_codes or [])],
            },
        ).mappings().first()
        db.commit()
        event_id = int(row["id"]) if row else None
    except Exception as exc:  # noqa: BLE001 - se degrada el tiempo real sin romper la escritura de negocio
        db.rollback()
        _open_breaker(exc)
        return None
    finally:
        db.close()

    _maybe_cleanup_old_events()
    return event_id


def _maybe_cleanup_old_events() -> None:
    global _last_cleanup_at
    now = time.monotonic()
    settings = get_settings()
    if settings.realtime_event_store != "db":
        return
    if now - _last_cleanup_at < _CLEANUP_INTERVAL_SECONDS:
        return
    if not _cleanup_lock.acquire(blocking=False):
        return
    try:
        _last_cleanup_at = now
        db = SessionLocal()
        try:
            db.execute(
                text(
                    f"""
                    DELETE FROM {_table()}
                    WHERE creado_en < NOW() - (:hours * INTERVAL '1 hour')
                    """
                ),
                {"hours": settings.realtime_event_retention_hours},
            )
            db.commit()
        finally:
            db.close()
    except Exception as exc:  # noqa: BLE001 - limpieza oportunista, no debe afectar la peticion
        logger.debug("Limpieza de %s omitida: %s", _table(), exc)
    finally:
        _cleanup_lock.release()


def fetch_events(
    *,
    since_id: int,
    role_code: str,
    modules: set[str],
    limit: int,
    scan_limit: int,
) -> tuple[list[dict[str, Any]], int, bool]:
    """Devuelve (eventos, nuevo_cursor, hay_mas) posteriores a ``since_id``."""
    settings = get_settings()
    normalized_modules = {module.strip().lower() for module in modules if module.strip()}
    effective_limit = max(1, min(limit, settings.realtime_poll_max_events))

    if settings.realtime_event_store == "memory":
        return _fetch_memory(
            since_id=since_id,
            role_code=role_code,
            modules=normalized_modules,
            limit=effective_limit,
        )

    if _breaker_is_open():
        raise RealtimeStoreUnavailable("Almacen de eventos temporalmente no disponible.")

    db = SessionLocal()
    try:
        rows = db.execute(
            text(
                f"""
                SELECT id, event, entity, action, record_id, payload, user_id,
                       occurred_at, module, related_modules, allowed_role_codes
                FROM {_table()}
                WHERE id > :since_id
                ORDER BY id ASC
                LIMIT :scan_limit
                """
            ),
            {"since_id": since_id, "scan_limit": max(scan_limit, effective_limit)},
        ).mappings().all()
    except Exception as exc:  # noqa: BLE001
        _open_breaker(exc)
        raise RealtimeStoreUnavailable("No se pudieron consultar los eventos en tiempo real.") from exc
    finally:
        db.close()

    matched: list[dict[str, Any]] = []
    last_processed_id = since_id
    has_more = False

    for row in rows:
        last_processed_id = int(row["id"])
        allowed_roles = [str(code).upper() for code in (row["allowed_role_codes"] or [])]
        payload = row["payload"]
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except json.JSONDecodeError:
                payload = {}
        timestamp = row["occurred_at"]
        event_data = {
            "id": last_processed_id,
            "event": row["event"],
            "entity": row["entity"],
            "action": row["action"],
            "record_id": str(row["record_id"]),
            "payload": payload or {},
            "user_id": str(row["user_id"]),
            "timestamp": timestamp.isoformat() if isinstance(timestamp, datetime) else str(timestamp),
            "module": row["module"],
            "related_modules": list(row["related_modules"] or []),
        }
        if _matches_user(
            event_data,
            role_code=role_code,
            modules=normalized_modules,
            allowed_role_codes=allowed_roles,
        ):
            matched.append(event_data)
            if len(matched) >= effective_limit:
                has_more = True
                break

    if not has_more and len(rows) >= max(scan_limit, effective_limit):
        has_more = True

    return matched, last_processed_id, has_more


def get_latest_event_id() -> int:
    settings = get_settings()
    if settings.realtime_event_store == "memory":
        with _memory_lock:
            return int(_memory_sequence)

    if _breaker_is_open():
        raise RealtimeStoreUnavailable("Almacen de eventos temporalmente no disponible.")

    db = SessionLocal()
    try:
        value = db.execute(text(f"SELECT COALESCE(MAX(id), 0) FROM {_table()}")).scalar()
        return int(value or 0)
    except Exception as exc:  # noqa: BLE001
        _open_breaker(exc)
        raise RealtimeStoreUnavailable("No se pudo obtener el cursor de eventos.") from exc
    finally:
        db.close()


def reset_realtime_store_state() -> None:
    """Limpia estado en memoria. Util en pruebas y reinicios controlados."""
    global _memory_sequence, _breaker_open_until, _breaker_logged_at, _last_cleanup_at
    with _memory_lock:
        _memory_events.clear()
        _memory_sequence = 0
    with _breaker_lock:
        _breaker_open_until = 0.0
        _breaker_logged_at = 0.0
    with _cleanup_lock:
        _last_cleanup_at = 0.0
