"""
Anthropic provider adapter using the `anthropic` Python SDK.

The SDK's `messages.stream()` context manager returns a helper that exposes
`text_stream` (an async iterator of raw text deltas) and
`get_final_message()` (awaitable that resolves once the stream closes and
returns the full message including usage statistics).

System messages are separated from the conversation history because the
Anthropic API takes them as a top-level `system` parameter rather than
embedding them in the messages list.
"""

from collections.abc import AsyncIterator

from anthropic import AsyncAnthropic

from app.db.models import Message
from app.providers.base import BaseProvider, StreamChunk, TokenUsage


class AnthropicProvider(BaseProvider):
    """Adapter for Anthropic Claude models (Opus, Sonnet, Haiku)."""

    name = "anthropic"

    async def stream(
        self, messages: list[Message], model: str, api_key: str
    ) -> AsyncIterator[StreamChunk]:
        """Stream a Claude completion for the given conversation history.

        Splits system messages out of the history (Anthropic API requires them
        as a separate `system` string), then streams text deltas via the SDK's
        `text_stream` async iterator.  Token counts are read from the final
        message object once the stream closes.
        """
        client = AsyncAnthropic(api_key=api_key)

        # Anthropic requires system prompts as a top-level param, not in messages.
        system_messages = [m for m in messages if m.role == "system"]
        chat_messages = [
            {"role": m.role, "content": m.content}
            for m in messages
            if m.role != "system"
        ]
        system = system_messages[0].content if system_messages else None

        kwargs: dict = {"model": model, "messages": chat_messages, "max_tokens": 4096}
        if system:
            kwargs["system"] = system

        async with client.messages.stream(**kwargs) as stream_ctx:
            async for text in stream_ctx.text_stream:
                yield StreamChunk(delta=text)

            # get_final_message() is available only after the stream finishes.
            final = await stream_ctx.get_final_message()
            usage = None
            if final.usage:
                usage = TokenUsage(
                    prompt_tokens=final.usage.input_tokens,
                    completion_tokens=final.usage.output_tokens,
                )

        yield StreamChunk(delta="", finish_reason="stop", usage=usage)

    async def test(self, api_key: str) -> bool:
        """Send a minimal prompt to verify the key is accepted by the Anthropic API."""
        try:
            client = AsyncAnthropic(api_key=api_key)
            resp = await client.messages.create(
                model="claude-haiku-4-5-20251001",
                messages=[{"role": "user", "content": "Say ok"}],
                max_tokens=5,
            )
            return bool(resp.content)
        except Exception:
            return False
