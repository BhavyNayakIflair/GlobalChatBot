from app.ai.providers.anthropic_provider import AnthropicProvider
from app.ai.providers.base import LLMProvider, StreamEvent, ToolCall
from app.ai.providers.fallback_provider import FallbackChainProvider
from app.ai.providers.gemini_provider import GeminiProvider
from app.ai.providers.mock_provider import MockProvider
from app.ai.providers.nvidia_provider import NVIDIAProvider
from app.ai.providers.openai_provider import OpenAIProvider
from app.core.config import settings

PROVIDERS: dict[str, type[LLMProvider]] = {
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "gemini": GeminiProvider,
    "nvidia": NVIDIAProvider,
    "mock": MockProvider,
}

PROVIDER_METADATA = {
    "openai": {"label": "OpenAI", "model": "gpt-4o-mini", "configured_by": "OPENAI_API_KEY"},
    "anthropic": {"label": "Anthropic", "model": settings.anthropic_model, "configured_by": "ANTHROPIC_API_KEY"},
    "gemini": {"label": "Google Gemini", "model": settings.gemini_model, "configured_by": "GEMINI_API_KEY"},
    "nvidia": {
        "label": "NVIDIA NIM",
        "model": settings.nvidia_model,
        "configured_by": "NVIDIA_API_KEY",
        "base_url": settings.nvidia_base_url,
    },
    "mock": {"label": "Offline mock", "model": "mock", "configured_by": None},
}


def provider_has_key(name: str) -> bool:
    """Return True if the provider has an API key configured."""
    if name == "openai":
        return bool(settings.openai_api_key)
    if name == "anthropic":
        return bool(settings.anthropic_api_key)
    if name == "gemini":
        return bool(settings.gemini_api_key)
    if name == "nvidia":
        return bool(settings.nvidia_api_key)
    if name == "mock":
        return True
    return False


def resolve_provider_name(requested: str | None) -> str:
    name = requested or settings.default_llm_provider
    if name in PROVIDERS and provider_has_key(name):
        return name
    return "mock"


def resolve_model_name(provider_name: str, requested: str | None = None) -> str:
    """Resolve provider defaults and replace the retired NVIDIA model on existing bots."""
    model = requested or PROVIDER_METADATA.get(provider_name, {}).get("model", settings.default_llm_model)
    if provider_name == "nvidia" and model in {
        "nvidia/nemotron-3-super-120b-a12b",
        "nvidia/nemotron-3.5-lightning-30b-a3b",
    }:
        return settings.nvidia_model
    return model


def get_provider(requested: str | None = None, enable_fallback: bool = True) -> LLMProvider:
    """Instantiate the requested provider, optionally wrapped in a fallback chain."""
    primary_name = requested or settings.default_llm_provider

    if not enable_fallback or not settings.enable_provider_fallback:
        return PROVIDERS[resolve_provider_name(primary_name)]()

    # Only use mock when no real provider has credentials. A mock response after a provider
    # outage looks successful but is fabricated and can hide a broken production configuration.
    chain: list[LLMProvider] = []
    configured_order = [p.strip().lower() for p in (settings.fallback_provider_order or "").split(",") if p.strip()]
    candidates = [primary_name, *configured_order, "nvidia", "openai", "anthropic", "gemini"]
    seen = set()

    for cand in candidates:
        if cand not in seen and cand in PROVIDERS and provider_has_key(cand):
            chain.append(PROVIDERS[cand]())
            seen.add(cand)

    if not chain:
        return MockProvider()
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
    "NVIDIAProvider",
    "PROVIDER_METADATA",
    "PROVIDERS",
    "StreamEvent",
    "ToolCall",
    "get_provider",
    "provider_has_key",
    "resolve_model_name",
    "resolve_provider_name",
]
