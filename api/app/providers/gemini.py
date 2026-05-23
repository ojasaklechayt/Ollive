"""
Gemini provider adapter using the `google-genai` SDK.

Note: this uses the newer `google-genai` package (not `google-generativeai`).
The async client lives at `client.aio`; streaming uses `generate_content_stream`.

Message roles are translated: our "assistant" role becomes "model" in Gemini's
API because that is the role name Gemini expects for prior assistant turns.
"""

from collections.abc import AsyncIterator

from google import genai
from google.genai import types

from app.db.models import Message
from app.providers.base import BaseProvider, StreamChunk, TokenUsage


class GeminiProvider(BaseProvider):
    """Adapter for Google Gemini models via the google-genai SDK."""

    name = "gemini"

    async def stream(
        self, messages: list[Message], model: str, api_key: str
    ) -> AsyncIterator[StreamChunk]:
        """Stream a Gemini completion for the given conversation history.

        Translates ORM Message objects into `types.Content` objects that
        Gemini expects, then yields text deltas as they arrive.  Usage
        metadata (token counts) is extracted from the final chunk.
        """
        client = genai.Client(api_key=api_key)

        # System messages go into system_instruction, not the contents list.
        # Gemini rejects "system" as a content role entirely.
        system_texts = [msg.content for msg in messages if msg.role == "system" and msg.content]

        # Only user/assistant turns go into contents.  Gemini requires strict
        # user/model alternation and rejects parts with empty text, so messages
        # with no content (e.g. unfilled assistant placeholders) are skipped.
        contents = [
            types.Content(
                role="user" if msg.role == "user" else "model",
                parts=[types.Part.from_text(text=msg.content)],
            )
            for msg in messages
            if msg.role in ("user", "assistant") and msg.content
        ]

        config = types.GenerateContentConfig(
            system_instruction=system_texts if system_texts else None,
        )

        usage: TokenUsage | None = None
        async for chunk in await client.aio.models.generate_content_stream(
            model=model,
            contents=contents,
            config=config,
        ):
            # chunk.text raises ValueError on chunks with no text content
            # (e.g. the final usage-only chunk or safety-blocked responses).
            try:
                text = chunk.text
            except (ValueError, AttributeError):
                text = None
            if text:
                yield StreamChunk(delta=text)
            # Usage metadata is populated on the final chunk only.
            if chunk.usage_metadata and chunk.usage_metadata.total_token_count:
                meta = chunk.usage_metadata
                usage = TokenUsage(
                    prompt_tokens=meta.prompt_token_count or 0,
                    completion_tokens=meta.candidates_token_count or 0,
                )

        yield StreamChunk(delta="", finish_reason="stop", usage=usage)

    async def test(self, api_key: str) -> bool:
        """Send a minimal prompt to verify the key is accepted by the Gemini API."""
        try:
            client = genai.Client(api_key=api_key)
            response = await client.aio.models.generate_content(
                model="gemini-2.5-flash",
                contents="Say ok",
            )
            return bool(response.text)
        except Exception:
            return False
