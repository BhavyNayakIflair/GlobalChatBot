import json
from collections.abc import Iterator

from openai import OpenAI

from app.ai.providers.base import LLMProvider, StreamEvent, ToolCall
from app.core.config import settings


class OpenAIProvider(LLMProvider):
    """OpenAI, or any OpenAI-compatible server (Azure proxy, Ollama, vLLM, OpenRouter) via OPENAI_BASE_URL."""

    name = "openai"

    def __init__(self):
        self.client = OpenAI(api_key=settings.openai_api_key, base_url=settings.openai_base_url)

    def stream(self, messages, *, model, temperature, max_tokens, tools=None) -> Iterator[StreamEvent]:
        kwargs: dict = {"model": model, "messages": messages, "temperature": temperature, "stream": True}
        # Official API uses max_completion_tokens; most compatible servers still expect max_tokens.
        kwargs["max_tokens" if settings.openai_base_url else "max_completion_tokens"] = max_tokens
        if tools:
            kwargs["tools"] = tools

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
