from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field


class RealtimeEvent(BaseModel):
    event: str
    entity: str
    action: str
    record_id: str
    payload: dict[str, Any] = Field(default_factory=dict)
    user_id: str
    timestamp: str
    module: str
    related_modules: list[str] = Field(default_factory=list)
    allowed_role_codes: list[str] = Field(default_factory=list)

    def to_client_payload(self) -> dict[str, Any]:
        data = self.model_dump()
        data.pop("allowed_role_codes", None)
        return data


def build_realtime_event(
    *,
    entity: str,
    action: str,
    record_id: int | str,
    user_id: int | str,
    module: str,
    payload: dict[str, Any] | None = None,
    related_modules: list[str] | None = None,
    allowed_role_codes: list[str] | None = None,
) -> RealtimeEvent:
    return RealtimeEvent(
        event=f"{entity}.{action}",
        entity=entity,
        action=action,
        record_id=str(record_id),
        payload=payload or {},
        user_id=str(user_id),
        timestamp=datetime.now(UTC).isoformat(),
        module=module,
        related_modules=related_modules or [],
        allowed_role_codes=[code.upper() for code in (allowed_role_codes or [])],
    )
