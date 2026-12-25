from types import SimpleNamespace

import pytest

from app.core.config import Settings
from app.core.security import create_access_token
from app.realtime import event_store
from app.realtime.schemas import build_realtime_event
from app.realtime.service import emit_entity_event


def _auth_headers(role_code: str = "ADMIN", user_id: int = 1) -> dict[str, str]:
    token = create_access_token(
        "tester",
        extra_claims={"user_id": user_id, "role_code": role_code, "role_name": role_code},
    )
    return {"Authorization": f"Bearer {token}"}


def _settings_with_mode(monkeypatch: pytest.MonkeyPatch, mode: str) -> Settings:
    monkeypatch.setenv("JWT_SECRET_KEY", "tests-only-jwt-secret-2026-with-32-bytes")
    monkeypatch.setenv("REALTIME_MODE", mode)
    monkeypatch.setenv("REALTIME_EVENT_STORE", "memory")
    return Settings(_env_file=None)


def test_memory_event_store_filters_by_role_and_modules() -> None:
    event_store.reset_realtime_store_state()
    admin_event = build_realtime_event(
        entity="carrera",
        action="created",
        record_id=5,
        user_id=1,
        module="carreras",
        payload={"nombre": "Ingenieria"},
        related_modules=["dashboard"],
        allowed_role_codes=["ADMIN"],
    )
    docente_event = build_realtime_event(
        entity="docente",
        action="updated",
        record_id=9,
        user_id=2,
        module="docentes",
        payload={},
        allowed_role_codes=["DOCENTE"],
    )
    assert event_store.persist_event(admin_event) == 1
    assert event_store.persist_event(docente_event) == 2
    assert event_store.get_latest_event_id() == 2

    admin_events, cursor, has_more = event_store.fetch_events(
        since_id=0,
        role_code="ADMIN",
        modules={"dashboard"},
        limit=10,
        scan_limit=100,
    )
    assert len(admin_events) == 1
    assert admin_events[0]["event"] == "carrera.created"
    assert admin_events[0]["id"] == 1
    assert "allowed_role_codes" not in admin_events[0]
    assert "_allowed_role_codes" not in admin_events[0]
    assert cursor == 2
    assert has_more is False

    docente_events, _, _ = event_store.fetch_events(
        since_id=0,
        role_code="DOCENTE",
        modules={"dashboard"},
        limit=10,
        scan_limit=100,
    )
    assert docente_events == []


def test_memory_event_store_paginates_incrementally() -> None:
    event_store.reset_realtime_store_state()
    for index in range(3):
        event = build_realtime_event(
            entity="asignatura",
            action="updated",
            record_id=index + 1,
            user_id=1,
            module="asignaturas",
            allowed_role_codes=[],
        )
        event_store.persist_event(event)

    first_batch, cursor, has_more = event_store.fetch_events(
        since_id=0,
        role_code="ADMIN",
        modules={"asignaturas"},
        limit=2,
        scan_limit=100,
    )
    assert [item["record_id"] for item in first_batch] == ["1", "2"]
    assert cursor == 2
    assert has_more is True

    second_batch, cursor2, has_more2 = event_store.fetch_events(
        since_id=cursor,
        role_code="ADMIN",
        modules={"asignaturas"},
        limit=2,
        scan_limit=100,
    )
    assert [item["record_id"] for item in second_batch] == ["3"]
    assert cursor2 == 3
    assert has_more2 is False


def test_events_endpoint_requires_authentication(client) -> None:
    response = client.get("/api/v1/realtime/events")
    assert response.status_code == 401


def test_events_endpoint_initializes_cursor_without_replaying_history(client) -> None:
    event_store.reset_realtime_store_state()
    emit_entity_event(
        entity="carrera",
        action="created",
        record_id=7,
        user_id=1,
        module="carreras",
        related_modules=["dashboard"],
        allowed_role_codes=["ADMIN"],
    )

    initial = client.get("/api/v1/realtime/events", headers=_auth_headers("ADMIN"))
    assert initial.status_code == 200
    initial_payload = initial.json()
    assert initial_payload["events"] == []
    assert initial_payload["last_event_id"] == 1

    polled = client.get(
        "/api/v1/realtime/events",
        params={"since_id": 0, "modules": "carreras"},
        headers=_auth_headers("ADMIN"),
    )
    assert polled.status_code == 200
    payload = polled.json()
    assert payload["last_event_id"] == 1
    assert payload["has_more"] is False
    assert len(payload["events"]) == 1
    event = payload["events"][0]
    assert event["event"] == "carrera.created"
    assert event["module"] == "carreras"
    assert event["related_modules"] == ["dashboard"]
    assert "allowed_role_codes" not in event

    forbidden_poll = client.get(
        "/api/v1/realtime/events",
        params={"since_id": 0, "modules": "carreras"},
        headers=_auth_headers("DOCENTE"),
    )
    assert forbidden_poll.status_code == 200
    assert forbidden_poll.json()["events"] == []


def test_events_endpoint_disabled_mode_returns_empty(client, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api.v1.routes import realtime as realtime_route

    settings = _settings_with_mode(monkeypatch, "disabled")
    monkeypatch.setattr(realtime_route, "get_settings", lambda: settings)
    response = client.get(
        "/api/v1/realtime/events",
        params={"since_id": 0, "modules": "carreras"},
        headers=_auth_headers("ADMIN"),
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "disabled"
    assert payload["events"] == []
    assert payload["last_event_id"] == 0


def test_stream_endpoint_rejects_when_polling_mode_is_active(client) -> None:
    response = client.get("/api/v1/realtime/stream", headers=_auth_headers("ADMIN"))
    assert response.status_code == 409


def test_stream_endpoint_rejects_query_token_by_default(client, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api.v1.routes import realtime as realtime_route

    settings = _settings_with_mode(monkeypatch, "sse")
    assert settings.realtime_allow_query_token is False
    monkeypatch.setattr(realtime_route, "get_settings", lambda: settings)
    token = create_access_token(
        "tester",
        extra_claims={"user_id": 1, "role_code": "ADMIN", "role_name": "ADMIN"},
    )
    response = client.get("/api/v1/realtime/stream", params={"token": token})
    assert response.status_code == 401


def test_sse_slot_limit_is_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api.v1.routes import realtime as realtime_route

    monkeypatch.setattr(realtime_route, "_active_sse_connections", 0)
    assert realtime_route._acquire_sse_slot(1) is True
    assert realtime_route._acquire_sse_slot(1) is False
    realtime_route._release_sse_slot()
    assert realtime_route._acquire_sse_slot(1) is True
    realtime_route._release_sse_slot()


def test_diagnostic_endpoint_requires_authentication(client) -> None:
    response = client.get("/api/v1/test-db")
    assert response.status_code == 401


def test_encode_sse_includes_id_event_and_data() -> None:
    from app.api.v1.routes.realtime import _encode_sse

    encoded = _encode_sse("realtime", {"event": "x.created"}, event_id=42).decode("utf-8")
    assert encoded.startswith("id: 42\n")
    assert "event: realtime\n" in encoded
    assert '"event": "x.created"' in encoded
    assert encoded.endswith("\n\n")


def test_events_endpoint_returns_503_when_store_unavailable(client, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api.v1.routes import realtime as realtime_route

    settings = SimpleNamespace(
        realtime_mode="polling",
        realtime_event_retention_hours=24,
        realtime_poll_max_events=100,
        realtime_poll_scan_limit=1000,
    )
    monkeypatch.setattr(realtime_route, "get_settings", lambda: settings)

    def _raise(*_args, **_kwargs):
        raise event_store.RealtimeStoreUnavailable("sin tabla")

    monkeypatch.setattr(realtime_route, "fetch_events", _raise)
    response = client.get(
        "/api/v1/realtime/events",
        params={"since_id": 0},
        headers=_auth_headers("ADMIN"),
    )
    assert response.status_code == 503
    assert response.headers.get("retry-after") == "15"
