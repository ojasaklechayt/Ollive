"""
OpenAI provider adapter using the `openai` Python SDK v1.

Streaming is done via the standard `stream=True` parameter on
`chat.completions.create`.  `stream_options={"include_usage": True}` tells
the API to send a final chunk with token counts after the last text delta.
"""

from collections.abc import AsyncIterator

from openai import AsyncOpenAI

from app.db.models import Message
from app.providers.base import BaseProvider, StreamChunk, TokenUsage


class OpenAIProvider(BaseProvider):
    """Adapter for OpenAI chat models (GPT-4o, GPT-4o-mini, etc.)."""

    name = "openai"

    async def stream(
        self, messages: list[Message], model: str, api_key: str
    ) -> AsyncIterator[StreamChunk]:
        """Stream a chat completion from the OpenAI API.

        Converts ORM Message objects to the `{"role": ..., "content": ...}`
        dicts that the OpenAI SDK expects, then yields text deltas.  The
        final SDK chunk carries usage statistics when `include_usage` is set.
        """
        client = AsyncOpenAI(api_key=api_key)
        oai_messages = [{"role": msg.role, "content": msg.content} for msg in messages]

        stream = await client.chat.completions.create(
            model=model,
            messages=oai_messages,
            stream=True,
            stream_options={"include_usage": True},  # last chunk has token counts
        )

        usage: TokenUsage | None = None
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield StreamChunk(delta=chunk.choices[0].delta.content)
            # The usage-only chunk arrives after all text chunks with empty choices.
            if chunk.usage:
                usage = TokenUsage(
                    prompt_tokens=chunk.usage.prompt_tokens,
                    completion_tokens=chunk.usage.completion_tokens,
                )

        yield StreamChunk(delta="", finish_reason="stop", usage=usage)

    async def test(self, api_key: str) -> bool:
        """Send a minimal prompt to verify the key is accepted by OpenAI."""
        try:
            client = AsyncOpenAI(api_key=api_key)
            resp = await client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": "Say ok"}],
                max_tokens=5,
            )
            return bool(resp.choices[0].message.content)
        except Exception:
            return False
