from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.background import BackgroundTask

from app.core.config import get_settings
from app.core.deps import get_current_user
from app.core.security import decode_access_token
from app.realtime.event_store import (
    RealtimeStoreUnavailable,
    fetch_events,
    get_latest_event_id,
)

router = APIRouter()
_bearer = HTTPBearer(auto_error=False)

_sse_slots_lock = threading.Lock()
_active_sse_connections = 0


def _acquire_sse_slot(limit: int) -> bool:
    global _active_sse_connections
    with _sse_slots_lock:
        if _active_sse_connections >= limit:
            return False
        _active_sse_connections += 1
        return True


def _release_sse_slot() -> None:
    global _active_sse_connections
    with _sse_slots_lock:
        _active_sse_connections = max(0, _active_sse_connections - 1)


def _resolve_realtime_user(
    credentials: HTTPAuthorizationCredentials | None,
    legacy_token: str | None,
) -> dict[str, str]:
    settings = get_settings()
    raw_token = credentials.credentials if credentials is not None else None
    if raw_token is None and legacy_token and settings.realtime_allow_query_token:
        raw_token = legacy_token

    if not raw_token:
        if legacy_token and not settings.realtime_allow_query_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Envie el token mediante el encabezado Authorization Bearer; el token por URL esta deshabilitado.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No autenticado.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(raw_token)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token invalido o expirado.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user_id = payload.get("user_id")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token sin user_id.")

    role_code = str(payload.get("role_code") or "").upper()
    if not role_code:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token sin role_code para tiempo real.")

    return {"user_id": str(user_id), "role_code": role_code}


def _parse_modules(modules: str) -> set[str]:
    return {module.strip().lower() for module in modules.split(",") if module.strip()}


def _encode_sse(event_name: str, payload: dict[str, Any], event_id: int | str | None = None) -> bytes:
    lines: list[str] = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event_name}")
    lines.append(f"data: {json.dumps(payload, ensure_ascii=False)}")
    return ("\n".join(lines) + "\n\n").encode("utf-8")


@router.get("/events")
def realtime_events(
    since_id: int | None = Query(default=None, ge=0),
    modules: str = Query(default=""),
    limit: int | None = Query(default=None, ge=1, le=500),
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """Polling incremental de eventos. Cada llamada es una peticion HTTP corta."""
    settings = get_settings()
    mode = settings.realtime_mode
    role_code = str(current_user.get("role_code") or "").upper()
    subscribed_modules = _parse_modules(modules)

    base_response: dict[str, Any] = {
        "mode": mode,
        "events": [],
        "last_event_id": since_id or 0,
        "has_more": False,
        "retention_hours": settings.realtime_event_retention_hours,
    }

    if mode == "disabled":
        return base_response

    if since_id is None:
        try:
            latest_id = get_latest_event_id()
        except RealtimeStoreUnavailable as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Tiempo real temporalmente no disponible.",
                headers={"Retry-After": "15"},
            ) from exc
        base_response["last_event_id"] = latest_id
        return base_response

    try:
        events, last_event_id, has_more = fetch_events(
            since_id=since_id,
            role_code=role_code,
            modules=subscribed_modules,
            limit=limit or settings.realtime_poll_max_events,
            scan_limit=settings.realtime_poll_scan_limit,
        )
    except RealtimeStoreUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tiempo real temporalmente no disponible.",
            headers={"Retry-After": "15"},
        ) from exc

    base_response.update(
        {
            "events": events,
            "last_event_id": last_event_id,
            "has_more": has_more,
        }
    )
    return base_response


@router.get("/stream")
async def realtime_stream(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    token: str | None = Query(default=None),
    modules: str = Query(default=""),
    since_id: int | None = Query(default=None, ge=0),
) -> StreamingResponse:
    settings = get_settings()

    if settings.realtime_mode == "disabled":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El tiempo real esta desactivado en el servidor.",
        )
    if settings.realtime_mode != "sse":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="SSE no esta habilitado; use /realtime/events (modo polling).",
        )

    current_user = _resolve_realtime_user(credentials, token)
    subscribed_modules = _parse_modules(modules)

    if not _acquire_sse_slot(settings.realtime_sse_max_connections):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Limite de conexiones SSE alcanzado.",
            headers={"Retry-After": "10"},
        )

    slot_state = {"released": False}

    def release_slot() -> None:
        if not slot_state["released"]:
            slot_state["released"] = True
            _release_sse_slot()

    header_cursor = request.headers.get("last-event-id")
    cursor = since_id
    if cursor is None and header_cursor and header_cursor.isdigit():
        cursor = int(header_cursor)

    if cursor is None:
        try:
            cursor = await asyncio.to_thread(get_latest_event_id)
        except RealtimeStoreUnavailable as exc:
            release_slot()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Tiempo real temporalmente no disponible.",
                headers={"Retry-After": "15"},
            ) from exc
    cursor = int(cursor or 0)

    max_connections = settings.realtime_sse_max_connections
    heartbeat_seconds = float(settings.realtime_sse_heartbeat_seconds)
    max_duration_seconds = float(settings.realtime_sse_max_duration_seconds)
    poll_interval_seconds = float(settings.realtime_sse_poll_interval_seconds)

    async def event_generator():
        nonlocal cursor
        started_at = time.monotonic()
        last_write_at = started_at
        try:
            yield _encode_sse(
                "connected",
                {
                    "event": "realtime.connected",
                    "mode": "sse",
                    "user_id": current_user["user_id"],
                    "role_code": current_user["role_code"],
                    "modules": sorted(subscribed_modules),
                    "cursor": cursor,
                    "heartbeat_seconds": heartbeat_seconds,
                    "max_duration_seconds": max_duration_seconds,
                    "max_connections": max_connections,
                },
            )

            while True:
                if await request.is_disconnected():
                    break

                elapsed = time.monotonic() - started_at
                if elapsed >= max_duration_seconds:
                    break

                try:
                    events, new_cursor, has_more = await asyncio.to_thread(
                        fetch_events,
                        since_id=cursor,
                        role_code=current_user["role_code"],
                        modules=subscribed_modules,
                        limit=settings.realtime_poll_max_events,
                        scan_limit=settings.realtime_poll_scan_limit,
                    )
                    cursor = new_cursor
                except RealtimeStoreUnavailable:
                    break

                if events:
                    for event in events:
                        yield _encode_sse("realtime", event, event_id=event.get("id"))
                    last_write_at = time.monotonic()
                elif time.monotonic() - last_write_at >= heartbeat_seconds:
                    yield b": ping\n\n"
                    last_write_at = time.monotonic()

                if has_more:
                    sleep_seconds = 0.05
                else:
                    sleep_seconds = min(poll_interval_seconds, heartbeat_seconds)
                remaining = max_duration_seconds - (time.monotonic() - started_at)
                if remaining <= 0:
                    break
                await asyncio.sleep(min(sleep_seconds, remaining))
        finally:
            release_slot()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
        background=BackgroundTask(release_slot),
    )
