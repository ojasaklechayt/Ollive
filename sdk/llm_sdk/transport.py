import asyncio
import logging
from typing import Protocol, runtime_checkable

import httpx

from llm_sdk.events import InferenceEvent

logger = logging.getLogger(__name__)


@runtime_checkable
class EventSink(Protocol):
    async def send(self, event: InferenceEvent) -> None: ...


class HTTPSink:
    def __init__(self, base_url: str, timeout: float = 2.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def start(self) -> None:
        self._client = httpx.AsyncClient(base_url=self._base_url, timeout=self._timeout)

    async def stop(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    async def send(self, event: InferenceEvent) -> None:
        if not self._client:
            return
        try:
            await self._client.post(
                "/ingest",
                content=event.model_dump_json(),
                headers={"content-type": "application/json"},
            )
        except Exception as exc:
            logger.warning("InferenceEvent send failed: %s", exc)


class AsyncQueueDispatcher:
    def __init__(self, sink: EventSink, maxsize: int = 1024) -> None:
        self._sink = sink
        self._queue: asyncio.Queue[InferenceEvent] = asyncio.Queue(maxsize=maxsize)
        self._worker: asyncio.Task | None = None  # type: ignore[type-arg]
        self._dropped: int = 0

    @property
    def dropped(self) -> int:
        return self._dropped

    async def start(self) -> None:
        if hasattr(self._sink, "start"):
            await self._sink.start()  # type: ignore[attr-defined]
        self._worker = asyncio.get_event_loop().create_task(
            self._run(), name="sdk-ingest-worker"
        )

    async def stop(self, drain_timeout: float = 5.0) -> None:
        if self._worker:
            try:
                await asyncio.wait_for(self._queue.join(), timeout=drain_timeout)
            except asyncio.TimeoutError:
                logger.warning(
                    "SDK dispatcher drain timed out after %.1fs", drain_timeout
                )
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                pass
            self._worker = None
        if hasattr(self._sink, "stop"):
            await self._sink.stop()  # type: ignore[attr-defined]

    async def emit(self, event: InferenceEvent) -> None:
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            self._dropped += 1
            logger.warning(
                "InferenceEvent dropped (queue full); total_dropped=%d", self._dropped
            )

    async def _run(self) -> None:
        while True:
            event = await self._queue.get()
            try:
                await self._sink.send(event)
            except Exception as exc:
                logger.warning("SDK worker send error: %s", exc)
            finally:
                self._queue.task_done()
