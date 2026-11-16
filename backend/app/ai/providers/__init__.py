from app.ai.providers.anthropic_provider import AnthropicProvider
from app.ai.providers.base import LLMProvider, StreamEvent, ToolCall
from app.ai.providers.fallback_provider import FallbackChainProvider
from app.ai.providers.gemini_provider import GeminiProvider
from app.ai.providers.mock_provider import MockProvider
from app.ai.providers.openai_provider import OpenAIProvider
from app.core.config import settings

PROVIDERS: dict[str, type[LLMProvider]] = {
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "gemini": GeminiProvider,
    "mock": MockProvider,
}


def provider_has_key(name: str) -> bool:
    """Return True if the provider has an API key configured."""
    if name == "openai":
        return bool(settings.openai_api_key)
    if name == "anthropic":
        return bool(settings.anthropic_api_key)
    if name == "gemini":
        return bool(settings.gemini_api_key)
    if name == "mock":
        return True
    return False


def resolve_provider_name(requested: str | None) -> str:
    name = requested or settings.default_llm_provider
    if name in PROVIDERS and provider_has_key(name):
        return name
    return "mock"


def get_provider(requested: str | None = None, enable_fallback: bool = True) -> LLMProvider:
    """Instantiate the requested provider, optionally wrapped in a fallback chain."""
    primary_name = requested or settings.default_llm_provider

    if not enable_fallback or not settings.enable_provider_fallback:
        return PROVIDERS[resolve_provider_name(primary_name)]()

    # Build active fallback chain: primary -> other available providers -> mock
    chain: list[LLMProvider] = []
    candidates = [primary_name, "openai", "anthropic", "gemini"]
    seen = set()

    for cand in candidates:
        if cand not in seen and cand in PROVIDERS and provider_has_key(cand):
            chain.append(PROVIDERS[cand]())
            seen.add(cand)

    # Always ensure mock is at the end of the chain
    if "mock" not in seen:
        chain.append(MockProvider())

    if len(chain) == 1:
        return chain[0]
    return FallbackChainProvider(chain)


__all__ = [
    "AnthropicProvider",
    "FallbackChainProvider",
    "GeminiProvider",
    "LLMProvider",
    "MockProvider",
    "OpenAIProvider",
    "PROVIDERS",
    "StreamEvent",
    "ToolCall",
    "get_provider",
    "provider_has_key",
    "resolve_provider_name",
]
