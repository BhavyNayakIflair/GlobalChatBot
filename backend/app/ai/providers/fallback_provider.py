"""Automatic fallback chain across multiple LLM providers with circuit breaker support."""

import logging
from collections.abc import AsyncIterator, Iterator

from app.ai.providers.base import LLMProvider, StreamEvent
from app.ai.providers.resilience import circuit_breaker

logger = logging.getLogger(__name__)


class FallbackChainProvider(LLMProvider):
    name = "fallback_chain"

    def __init__(self, providers: list[LLMProvider]):
        self.providers = [p for p in providers if p is not None]

    def stream(self, messages, *, model, temperature, max_tokens, tools=None) -> Iterator[StreamEvent]:
        errors = []
        for idx, provider in enumerate(self.providers):
            if circuit_breaker.is_open(provider.name):
                errors.append(f"{provider.name}: circuit open")
                continue
            target_model = model
            if idx > 0:
                from app.ai.providers import resolve_model_name
                target_model = resolve_model_name(provider.name, None)
            try:
                logger.info("Attempting generation with provider: %s", provider.name)
                gen = provider.stream(
                    messages,
                    model=target_model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    tools=tools,
                )
                yielded = False
                for event in gen:
                    yielded = True
                    yield event
                if yielded:
                    circuit_breaker.record_success(provider.name)
                    return
                circuit_breaker.record_failure(provider.name)
                errors.append(f"{provider.name}: empty completion")
            except Exception as exc:
                circuit_breaker.record_failure(provider.name)
                logger.warning("Provider %s failed during stream: %s. Falling back.", provider.name, exc)
                errors.append(f"{provider.name}: {type(exc).__name__}")

        raise RuntimeError(f"All providers in fallback chain failed: {'; '.join(errors)}")

    async def astream(self, messages, *, model, temperature, max_tokens, tools=None) -> AsyncIterator[StreamEvent]:
        errors = []
        for idx, provider in enumerate(self.providers):
            if circuit_breaker.is_open(provider.name):
                errors.append(f"{provider.name}: circuit open")
                continue
            target_model = model
            if idx > 0:
                from app.ai.providers import resolve_model_name
                target_model = resolve_model_name(provider.name, None)
            try:
                logger.info("Attempting async generation with provider: %s", provider.name)
                yielded = False
                async for event in provider.astream(
                    messages,
                    model=target_model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    tools=tools,
                ):
                    yielded = True
                    yield event
                if yielded:
                    circuit_breaker.record_success(provider.name)
                    return
                circuit_breaker.record_failure(provider.name)
                errors.append(f"{provider.name}: empty completion")
            except Exception as exc:
                circuit_breaker.record_failure(provider.name)
                logger.warning("Provider %s failed during async stream: %s. Falling back.", provider.name, exc)
                errors.append(f"{provider.name}: {type(exc).__name__}")

        raise RuntimeError(f"All providers in fallback chain failed: {'; '.join(errors)}")
