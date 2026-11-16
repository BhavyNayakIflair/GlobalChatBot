"""Automatic fallback chain across multiple LLM providers.

If the primary provider fails (rate limits, network timeouts, API outages),
it automatically fails over to the next configured provider in the chain.
"""

import logging
from collections.abc import AsyncIterator, Iterator

from app.ai.providers.base import LLMProvider, StreamEvent

logger = logging.getLogger(__name__)


class FallbackChainProvider(LLMProvider):
    name = "fallback_chain"

    def __init__(self, providers: list[LLMProvider]):
        self.providers = [p for p in providers if p is not None]

    def stream(self, messages, *, model, temperature, max_tokens, tools=None) -> Iterator[StreamEvent]:
        errors = []
        for provider in self.providers:
            try:
                logger.info("Attempting generation with provider: %s", provider.name)
                # Test iterator before committing
                gen = provider.stream(messages, model=model, temperature=temperature, max_tokens=max_tokens, tools=tools)
                yielded = False
                for event in gen:
                    yielded = True
                    yield event
                if yielded:
                    return
            except Exception as exc:
                logger.warning("Provider %s failed during stream: %s. Falling back.", provider.name, exc)
                errors.append(f"{provider.name}: {exc}")

        raise RuntimeError(f"All providers in fallback chain failed: {'; '.join(errors)}")

    async def astream(self, messages, *, model, temperature, max_tokens, tools=None) -> AsyncIterator[StreamEvent]:
        errors = []
        for provider in self.providers:
            try:
                logger.info("Attempting async generation with provider: %s", provider.name)
                yielded = False
                async for event in provider.astream(messages, model=model, temperature=temperature, max_tokens=max_tokens, tools=tools):
                    yielded = True
                    yield event
                if yielded:
                    return
            except Exception as exc:
                logger.warning("Provider %s failed during async stream: %s. Falling back.", provider.name, exc)
                errors.append(f"{provider.name}: {exc}")

        raise RuntimeError(f"All providers in fallback chain failed: {'; '.join(errors)}")
