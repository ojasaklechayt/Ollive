import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from time import monotonic_ns
from typing import Any

from llm_sdk.events import InferenceEvent, Status, TokenUsage
from llm_sdk.previews import truncate
from llm_sdk.transport import AsyncQueueDispatcher

logger = logging.getLogger(__name__)

try:
    from importlib.metadata import version as _pkg_version

    _SDK_VERSION = _pkg_version("ollive-llm-sdk")
except Exception:
    _SDK_VERSION = "0.1.0"


@dataclass
class CallContext:
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    input_preview: str


class InstrumentedProvider:
    def __init__(self, inner: Any, dispatcher: AsyncQueueDispatcher) -> None:
        self._inner = inner
        self._dispatcher = dispatcher

    @property
    def name(self) -> str:
        return self._inner.name  # type: ignore[no-any-return]

    async def stream(
        self,
        messages: Any,
        model: str,
        api_key: str,
        *,
        context: CallContext,
    ) -> AsyncIterator[Any]:
        started_wall = datetime.now(timezone.utc)
        started_mono = monotonic_ns()
        first_chunk_mono: int | None = None
        chunks_out: list[str] = []
        usage_data: Any = None
        status: Status = "success"
        err: Exception | None = None

        try:
            async for chunk in self._inner.stream(messages, model, api_key):
                if first_chunk_mono is None:
                    first_chunk_mono = monotonic_ns()
                if chunk.delta:
                    chunks_out.append(chunk.delta)
                if chunk.usage:
                    usage_data = chunk.usage
                yield chunk
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except GeneratorExit:
            status = "cancelled"
            raise
        except Exception as e:
            status = "error"
            err = e
            raise
        finally:
            ended_mono = monotonic_ns()
            event = _build_event(
                context=context,
                provider_name=self._inner.name,
                model=model,
                started_wall=started_wall,
                started_mono=started_mono,
                ended_mono=ended_mono,
                first_chunk_mono=first_chunk_mono,
                chunks_out=chunks_out,
                usage_data=usage_data,
                status=status,
                err=err,
            )
            await self._dispatcher.emit(event)

    async def test(self, api_key: str) -> bool:
        return await self._inner.test(api_key)  # type: ignore[no-any-return]


def _build_event(
    *,
    context: CallContext,
    provider_name: str,
    model: str,
    started_wall: datetime,
    started_mono: int,
    ended_mono: int,
    first_chunk_mono: int | None,
    chunks_out: list[str],
    usage_data: Any,
    status: Status,
    err: Exception | None,
) -> InferenceEvent:
    elapsed_ms = max(0, (ended_mono - started_mono) // 1_000_000)
    ended_wall = started_wall + timedelta(milliseconds=elapsed_ms)

    ttft_ms: int | None = None
    if first_chunk_mono is not None:
        ttft_ms = max(0, (first_chunk_mono - started_mono) // 1_000_000)

    usage: TokenUsage | None = None
    if usage_data is not None:
        prompt = getattr(usage_data, "prompt_tokens", None)
        completion = getattr(usage_data, "completion_tokens", None)
        total = getattr(usage_data, "total_tokens", None)
        if total is None and (prompt is not None or completion is not None):
            total = (prompt or 0) + (completion or 0)
        usage = TokenUsage(
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=total,
        )

    return InferenceEvent(
        event_id=uuid.uuid4(),
        conversation_id=context.conversation_id,
        message_id=context.message_id,
        provider=provider_name,
        model=model,
        status=status,
        started_at=started_wall,
        ended_at=ended_wall,
        latency_ms=elapsed_ms,
        ttft_ms=ttft_ms,
        usage=usage,
        error_type=type(err).__name__ if err is not None else None,
        error_message=truncate(str(err)) if err is not None else None,
        input_preview=context.input_preview,
        output_preview=truncate("".join(chunks_out)),
        sdk_version=_SDK_VERSION,
    )
