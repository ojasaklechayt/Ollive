"""
Provider abstraction layer.

`BaseProvider` defines the contract every LLM adapter must satisfy.
Each concrete provider (Gemini, OpenAI, Anthropic) implements two methods:
- `stream()` — async generator that yields `StreamChunk` objects token-by-token.
- `test()`   — makes a minimal API call to verify the key works.

`StreamChunk` carries a text delta on every iteration and optionally a
`finish_reason` + `TokenUsage` on the final iteration so callers can log
prompt/completion token counts.
"""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from pydantic import BaseModel

from app.db.models import Message


class TokenUsage(BaseModel):
    """Token counts reported by the provider at the end of a stream."""

    prompt_tokens: int
    completion_tokens: int


class StreamChunk(BaseModel):
    """A single unit of data yielded by a provider's stream() method.

    On intermediate chunks `delta` contains new text; `finish_reason` and
    `usage` are None.  On the final chunk `delta` is empty, `finish_reason`
    is set (e.g. "stop"), and `usage` may contain token counts.
    """

    delta: str = ""
    finish_reason: str | None = None
    usage: TokenUsage | None = None


class BaseProvider(ABC):
    """Abstract base class for all LLM provider adapters."""

    name: str  # provider identifier matching the provider_keys.provider column

    @abstractmethod
    async def stream(
        self, messages: list[Message], model: str, api_key: str
    ) -> AsyncIterator[StreamChunk]:
        """Stream a completion for the given conversation history.

        Args:
            messages: Full ordered history (user + assistant turns).
            model:    Provider-specific model name, e.g. "gemini-2.0-flash".
            api_key:  Raw API key retrieved from provider_keys.
        Yields:
            StreamChunk objects; the final chunk has finish_reason set.
        """
        ...

    @abstractmethod
    async def test(self, api_key: str) -> bool:
        """Make a minimal API call to verify the key is valid.

        Returns True if the call succeeds, False on any error.  Exceptions
        are swallowed so the settings UI can show a simple pass/fail result.
        """
        ...
