import asyncio

import pytest

from app.realtime.broker import RealtimeBroker
from app.realtime.schemas import build_realtime_event


def test_build_realtime_event_excludes_internal_role_filter_from_client_payload() -> None:
    event = build_realtime_event(
        entity="estudiante",
        action="updated",
        record_id=7,
        user_id=3,
        module="estudiantes",
        payload={"nombre_completo": "Ana Perez"},
        related_modules=["dashboard"],
        allowed_role_codes=["ADMIN", "ASISTENTE_ACADEMICO"],
    )

    payload = event.to_client_payload()

    assert payload["event"] == "estudiante.updated"
    assert payload["module"] == "estudiantes"
    assert payload["related_modules"] == ["dashboard"]
    assert "allowed_role_codes" not in payload


@pytest.mark.anyio
async def test_realtime_broker_filters_by_role_and_module() -> None:
    broker = RealtimeBroker()
    admin = await broker.subscribe(user_id="1", role_code="ADMIN", modules={"estudiantes"})
    docente = await broker.subscribe(user_id="2", role_code="DOCENTE", modules={"dashboard"})

    event = build_realtime_event(
        entity="estudiante",
        action="created",
        record_id=10,
        user_id=1,
        module="estudiantes",
        related_modules=["dashboard"],
        allowed_role_codes=["ADMIN", "ASISTENTE_ACADEMICO"],
    )

    broker.publish(event)

    received = await asyncio.wait_for(admin.queue.get(), timeout=1)
    assert received.record_id == "10"

    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(docente.queue.get(), timeout=0.2)
