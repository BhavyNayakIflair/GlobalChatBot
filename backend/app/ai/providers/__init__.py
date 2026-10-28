from app.ai.providers.base import LLMProvider, StreamEvent, ToolCall
from app.ai.providers.mock_provider import MockProvider
from app.ai.providers.openai_provider import OpenAIProvider
from app.core.config import settings

# Add a new provider (Anthropic, Gemini, ...) by implementing LLMProvider and registering it here.
PROVIDERS: dict[str, type[LLMProvider]] = {
    "openai": OpenAIProvider,
    "mock": MockProvider,
}


def resolve_provider_name(requested: str | None) -> str:
    name = requested or settings.llm_provider
    if name == "openai" and not settings.openai_api_key:
        return "mock"
    return name if name in PROVIDERS else "mock"


def get_provider(requested: str | None = None) -> LLMProvider:
    return PROVIDERS[resolve_provider_name(requested)]()


__all__ = ["LLMProvider", "PROVIDERS", "StreamEvent", "ToolCall", "get_provider", "resolve_provider_name"]
