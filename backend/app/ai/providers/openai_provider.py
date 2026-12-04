import json
import logging
from collections.abc import AsyncIterator, Iterator

from openai import AsyncOpenAI, OpenAI

from app.ai.providers.base import LLMProvider, StreamEvent, ToolCall
from app.core.config import settings

logger = logging.getLogger(__name__)


class OpenAIProvider(LLMProvider):
    """OpenAI, or any OpenAI-compatible server (Azure proxy, Ollama, vLLM, OpenRouter) via OPENAI_BASE_URL."""

    name = "openai"
    api_key_setting = "openai_api_key"
    base_url_setting = "openai_base_url"

    def __init__(self):
        # Configure with explicit timeouts (30s) and retries (2)
        self.api_key = getattr(settings, self.api_key_setting)
        self.base_url = getattr(settings, self.base_url_setting)
        self.client = OpenAI(
            api_key=self.api_key or "mock-key",
            base_url=self.base_url,
            timeout=settings.llm_timeout_seconds,
            max_retries=2,
        )
        self.async_client = AsyncOpenAI(
            api_key=self.api_key or "mock-key",
            base_url=self.base_url,
            timeout=settings.llm_timeout_seconds,
            max_retries=2,
        )

    def _prepare_kwargs(self, messages, *, model, temperature, max_tokens, tools=None) -> dict:
        kwargs: dict = {"model": model, "messages": messages, "temperature": temperature, "stream": True}
        kwargs["max_tokens" if self.base_url else "max_completion_tokens"] = max_tokens
        if tools:
            kwargs["tools"] = tools
        return kwargs

    def _log_empty_completion(self, model: str, finish_reasons: list[str], reasoning_only: bool) -> None:
        logger.warning(
            "Provider %s returned no visible text (model=%s, finish_reason=%s, reasoning_only=%s)",
            self.name,
            model,
            ",".join(finish_reasons) or "missing",
            reasoning_only,
        )

    def stream(self, messages, *, model, temperature, max_tokens, tools=None) -> Iterator[StreamEvent]:
        kwargs = self._prepare_kwargs(messages, model=model, temperature=temperature, max_tokens=max_tokens, tools=tools)
        pending: dict[int, dict] = {}
        finish_reasons: list[str] = []
        has_text = False
        reasoning_only = False
        for chunk in self.client.chat.completions.create(**kwargs):
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            delta = choice.delta
            if delta.content:
                has_text = True
                yield StreamEvent(type="text", text=delta.content)
            elif getattr(delta, "reasoning_content", None) or getattr(delta, "reasoning", None):
                reasoning_only = True
            if choice.finish_reason:
                finish_reasons.append(choice.finish_reason)
            for tc in delta.tool_calls or []:
                slot = pending.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
                if tc.id:
                    slot["id"] = tc.id
                if tc.function:
                    slot["name"] += tc.function.name or ""
                    slot["arguments"] += tc.function.arguments or ""

        if pending:
            calls = []
            for slot in pending.values():
                try:
                    args = json.loads(slot["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = {}
                calls.append(ToolCall(id=slot["id"], name=slot["name"], arguments=args))
            yield StreamEvent(type="tool_calls", tool_calls=calls)
        elif not has_text:
            self._log_empty_completion(model, finish_reasons, reasoning_only)

    async def astream(self, messages, *, model, temperature, max_tokens, tools=None) -> AsyncIterator[StreamEvent]:
        kwargs = self._prepare_kwargs(messages, model=model, temperature=temperature, max_tokens=max_tokens, tools=tools)
        pending: dict[int, dict] = {}
        finish_reasons: list[str] = []
        has_text = False
        reasoning_only = False
        stream = await self.async_client.chat.completions.create(**kwargs)
        async for chunk in stream:
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            delta = choice.delta
            if delta.content:
                has_text = True
                yield StreamEvent(type="text", text=delta.content)
            elif getattr(delta, "reasoning_content", None) or getattr(delta, "reasoning", None):
                reasoning_only = True
            if choice.finish_reason:
                finish_reasons.append(choice.finish_reason)
            for tc in delta.tool_calls or []:
                slot = pending.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
                if tc.id:
                    slot["id"] = tc.id
                if tc.function:
                    slot["name"] += tc.function.name or ""
                    slot["arguments"] += tc.function.arguments or ""

        if pending:
            calls = []
            for slot in pending.values():
                try:
                    args = json.loads(slot["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = {}
                calls.append(ToolCall(id=slot["id"], name=slot["name"], arguments=args))
            yield StreamEvent(type="tool_calls", tool_calls=calls)
        elif not has_text:
            self._log_empty_completion(model, finish_reasons, reasoning_only)
