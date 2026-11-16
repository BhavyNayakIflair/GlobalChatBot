import json
from collections.abc import AsyncIterator, Iterator

from openai import AsyncOpenAI, OpenAI

from app.ai.providers.base import LLMProvider, StreamEvent, ToolCall
from app.core.config import settings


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
            timeout=30.0,
            max_retries=2,
        )
        self.async_client = AsyncOpenAI(
            api_key=self.api_key or "mock-key",
            base_url=self.base_url,
            timeout=30.0,
            max_retries=2,
        )

    def _prepare_kwargs(self, messages, *, model, temperature, max_tokens, tools=None) -> dict:
        kwargs: dict = {"model": model, "messages": messages, "temperature": temperature, "stream": True}
        kwargs["max_tokens" if self.base_url else "max_completion_tokens"] = max_tokens
        if tools:
            kwargs["tools"] = tools
        return kwargs

    def stream(self, messages, *, model, temperature, max_tokens, tools=None) -> Iterator[StreamEvent]:
        kwargs = self._prepare_kwargs(messages, model=model, temperature=temperature, max_tokens=max_tokens, tools=tools)
        pending: dict[int, dict] = {}
        for chunk in self.client.chat.completions.create(**kwargs):
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                yield StreamEvent(type="text", text=delta.content)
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

    async def astream(self, messages, *, model, temperature, max_tokens, tools=None) -> AsyncIterator[StreamEvent]:
        kwargs = self._prepare_kwargs(messages, model=model, temperature=temperature, max_tokens=max_tokens, tools=tools)
        pending: dict[int, dict] = {}
        stream = await self.async_client.chat.completions.create(**kwargs)
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                yield StreamEvent(type="text", text=delta.content)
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
