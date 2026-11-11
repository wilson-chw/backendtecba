from __future__ import annotations

import asyncio
from dataclasses import dataclass
from itertools import count

from app.realtime.schemas import RealtimeEvent


@dataclass
class RealtimeSubscriber:
    client_id: int
    user_id: str
    role_code: str
    modules: set[str]
    queue: asyncio.Queue[RealtimeEvent]


class RealtimeBroker:
    def __init__(self) -> None:
        self._subscribers: dict[int, RealtimeSubscriber] = {}
        self._sequence = count(1)
        self._loop: asyncio.AbstractEventLoop | None = None

    async def subscribe(
        self,
        *,
        user_id: str,
        role_code: str,
        modules: set[str],
    ) -> RealtimeSubscriber:
        self._loop = asyncio.get_running_loop()
        subscriber = RealtimeSubscriber(
            client_id=next(self._sequence),
            user_id=user_id,
            role_code=role_code.upper(),
            modules={module.strip().lower() for module in modules if module.strip()},
            queue=asyncio.Queue(maxsize=100),
        )
        self._subscribers[subscriber.client_id] = subscriber
        return subscriber

    def unsubscribe(self, client_id: int) -> None:
        self._subscribers.pop(client_id, None)

    def publish(self, event: RealtimeEvent) -> None:
        if not self._subscribers or self._loop is None:
            return

        for subscriber in tuple(self._subscribers.values()):
            if not self._matches(subscriber, event):
                continue
            self._loop.call_soon_threadsafe(self._enqueue, subscriber.queue, event)

    @staticmethod
    def _enqueue(queue: asyncio.Queue[RealtimeEvent], event: RealtimeEvent) -> None:
        if queue.full():
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        queue.put_nowait(event)

    @staticmethod
    def _matches(subscriber: RealtimeSubscriber, event: RealtimeEvent) -> bool:
        if event.allowed_role_codes and subscriber.role_code not in event.allowed_role_codes:
            return False

        if not subscriber.modules:
            return True

        event_modules = {event.module, *event.related_modules}
        return any(module in event_modules for module in subscriber.modules)


realtime_broker = RealtimeBroker()
