"""
Provider registry — maps provider name strings to adapter instances.

A single instance of each provider adapter is created at import time and
reused across requests.  Provider adapters are stateless (all state — the
API key, the model name — is passed in per call), so sharing instances is safe.

To add a new provider:
1. Create `app/providers/<name>.py` implementing `BaseProvider`.
2. Import and register it in `_providers` below.
3. Add the provider name to `VALID_PROVIDERS` in `app/usecases/settings.py`.
"""

from app.providers.anthropic import AnthropicProvider
from app.providers.base import BaseProvider
from app.providers.gemini import GeminiProvider
from app.providers.openai import OpenAIProvider

# Keyed by the provider name stored in provider_keys.provider.
_providers: dict[str, BaseProvider] = {
    "gemini": GeminiProvider(),
    "openai": OpenAIProvider(),
    "anthropic": AnthropicProvider(),
}


def get_provider(name: str) -> BaseProvider:
    """Return the adapter for the given provider name.

    Raises ValueError if the name is not registered — this should never
    happen in practice because the use-case layer validates provider names
    before they reach here.
    """
    provider = _providers.get(name)
    if not provider:
        raise ValueError(f"Unknown provider: {name}")
    return provider


def list_provider_names() -> list[str]:
    """Return the list of all registered provider names."""
    return list(_providers.keys())
