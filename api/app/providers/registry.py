from llm_sdk.instrumented import InstrumentedProvider

from app.providers.anthropic import AnthropicProvider
from app.providers.gemini import GeminiProvider
from app.providers.openai import OpenAIProvider
from app.sdk_setup import dispatcher

_providers: dict[str, InstrumentedProvider] = {
    "gemini": InstrumentedProvider(GeminiProvider(), dispatcher),
    "openai": InstrumentedProvider(OpenAIProvider(), dispatcher),
    "anthropic": InstrumentedProvider(AnthropicProvider(), dispatcher),
}


def get_provider(name: str) -> InstrumentedProvider:
    provider = _providers.get(name)
    if not provider:
        raise ValueError(f"Unknown provider: {name}")
    return provider


def list_provider_names() -> list[str]:
    return list(_providers.keys())
