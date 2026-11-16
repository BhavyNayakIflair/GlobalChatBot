"""Google Gemini provider via Google AI Studio / Gemini API."""

import json
import logging
from collections.abc import AsyncIterator, Iterator

import httpx

from app.ai.providers.base import LLMProvider, StreamEvent, ToolCall
from app.core.config import settings

logger = logging.getLogger(__name__)


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self):
        self.api_key = settings.gemini_api_key
        self.base_url = (settings.gemini_base_url or "https://generativelanguage.googleapis.com").rstrip("/")

    def _convert_contents(self, messages: list[dict]) -> tuple[dict | None, list[dict]]:
        system_instruction = None
        contents: list[dict] = []
        for msg in messages:
            role = msg.get("role")
            content = msg.get("content") or ""
            if role == "system":
                system_instruction = {"parts": [{"text": content}]}
            elif role == "user":
                contents.append({"role": "user", "parts": [{"text": content}]})
            elif role == "assistant":
                parts = []
                if content:
                    parts.append({"text": content})
                for tc in msg.get("tool_calls", []):
                    fn = tc.get("function", {})
                    args = json.loads(fn.get("arguments", "{}")) if isinstance(fn.get("arguments"), str) else fn.get("arguments", {})
                    parts.append({"functionCall": {"name": fn.get("name"), "args": args}})
                if parts:
                    contents.append({"role": "model", "parts": parts})
            elif role == "tool":
                try:
                    resp = json.loads(content)
                except Exception:
                    resp = {"result": content}
                contents.append({
                    "role": "function",
                    "parts": [{"functionResponse": {"name": msg.get("name", "tool"), "response": resp}}],
                })
        return system_instruction, contents

    def _convert_tools(self, tools: list[dict] | None) -> list[dict] | None:
        if not tools:
            return None
        declarations = []
        for t in tools:
            fn = t.get("function", {})
            declarations.append({
                "name": fn.get("name"),
                "description": fn.get("description", ""),
                "parameters": fn.get("parameters", {"type": "object"}),
            })
        return [{"function_declarations": declarations}]

    def stream(self, messages, *, model, temperature, max_tokens, tools=None) -> Iterator[StreamEvent]:
        system_instruction, contents = self._convert_contents(messages)
        gemini_tools = self._convert_tools(tools)
        effective_model = model or settings.gemini_model
        url = f"{self.base_url}/v1beta/models/{effective_model}:streamGenerateContent?alt=sse&key={self.api_key}"

        payload: dict = {
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system_instruction:
            payload["system_instruction"] = system_instruction
        if gemini_tools:
            payload["tools"] = gemini_tools

        with httpx.Client(timeout=30.0) as client:
            with client.stream("POST", url, json=payload) as resp:
                resp.raise_for_status()
                tool_calls: list[ToolCall] = []
                for line in resp.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    try:
                        chunk = json.loads(line[6:].strip())
                    except json.JSONDecodeError:
                        continue
                    candidates = chunk.get("candidates", [])
                    if not candidates:
                        continue
                    parts = candidates[0].get("content", {}).get("parts", [])
                    for part in parts:
                        if "text" in part:
                            yield StreamEvent(type="text", text=part["text"])
                        elif "functionCall" in part:
                            fc = part["functionCall"]
                            tool_calls.append(ToolCall(id=fc.get("name", "call"), name=fc.get("name"), arguments=fc.get("args", {})))
                if tool_calls:
                    yield StreamEvent(type="tool_calls", tool_calls=tool_calls)

    async def astream(self, messages, *, model, temperature, max_tokens, tools=None) -> AsyncIterator[StreamEvent]:
        system_instruction, contents = self._convert_contents(messages)
        gemini_tools = self._convert_tools(tools)
        effective_model = model or settings.gemini_model
        url = f"{self.base_url}/v1beta/models/{effective_model}:streamGenerateContent?alt=sse&key={self.api_key}"

        payload: dict = {
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system_instruction:
            payload["system_instruction"] = system_instruction
        if gemini_tools:
            payload["tools"] = gemini_tools

        async with httpx.AsyncClient(timeout=30.0) as client:
            async with client.stream("POST", url, json=payload) as resp:
                resp.raise_for_status()
                tool_calls: list[ToolCall] = []
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    try:
                        chunk = json.loads(line[6:].strip())
                    except json.JSONDecodeError:
                        continue
                    candidates = chunk.get("candidates", [])
                    if not candidates:
                        continue
                    parts = candidates[0].get("content", {}).get("parts", [])
                    for part in parts:
                        if "text" in part:
                            yield StreamEvent(type="text", text=part["text"])
                        elif "functionCall" in part:
                            fc = part["functionCall"]
                            tool_calls.append(ToolCall(id=fc.get("name", "call"), name=fc.get("name"), arguments=fc.get("args", {})))
                if tool_calls:
                    yield StreamEvent(type="tool_calls", tool_calls=tool_calls)
