from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from app.core.security import decode_access_token
from app.realtime.broker import realtime_broker
from app.realtime.service import emit_entity_event

router = APIRouter()


def _get_current_user_from_realtime_token(token: str) -> dict[str, str]:
    try:
        payload = decode_access_token(token)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token invalido o expirado.") from exc

    user_id = payload.get("user_id")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token sin user_id.")

    role_code = str(payload.get("role_code") or "").upper()
    if not role_code:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Token sin role_code para tiempo real.")

    return {
        "user_id": str(user_id),
        "role_code": role_code,
    }


def _encode_sse(event_name: str, payload: dict) -> bytes:
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")


@router.get("/stream")
async def realtime_stream(
    request: Request,
    token: str = Query(..., min_length=10),
    modules: str = Query(default=""),
) -> StreamingResponse:
    current_user = _get_current_user_from_realtime_token(token)
    subscribed_modules = {
        module.strip().lower()
        for module in modules.split(",")
        if module.strip()
    }

    subscriber = await realtime_broker.subscribe(
        user_id=current_user["user_id"],
        role_code=current_user["role_code"],
        modules=subscribed_modules,
    )

    emit_entity_event(
        entity="usuario",
        action="conectado",
        record_id=subscriber.client_id,
        user_id=current_user["user_id"],
        module="realtime",
        payload={"modules": sorted(subscribed_modules)},
        related_modules=["dashboard"],
        allowed_role_codes=[current_user["role_code"]],
    )

    async def event_generator():
        try:
            yield _encode_sse(
                "connected",
                {
                    "event": "usuario.conectado",
                    "user_id": current_user["user_id"],
                    "role_code": current_user["role_code"],
                    "modules": sorted(subscribed_modules),
                },
            )

            while True:
                if await request.is_disconnected():
                    break

                try:
                    event = await asyncio.wait_for(subscriber.queue.get(), timeout=15)
                except TimeoutError:
                    yield b": ping\n\n"
                    continue

                yield _encode_sse("realtime", event.to_client_payload())
        finally:
            realtime_broker.unsubscribe(subscriber.client_id)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
