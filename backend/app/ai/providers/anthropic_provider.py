"""Anthropic Claude provider via Messages API."""

import json
import logging
from collections.abc import AsyncIterator, Iterator

import httpx

from app.ai.providers.base import LLMProvider, StreamEvent, ToolCall
from app.core.config import settings

logger = logging.getLogger(__name__)


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self):
        self.api_key = settings.anthropic_api_key
        self.base_url = (settings.anthropic_base_url or "https://api.anthropic.com").rstrip("/")
        self.headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

    def _convert_messages(self, messages: list[dict]) -> tuple[str, list[dict]]:
        system_prompts: list[str] = []
        anthropic_messages: list[dict] = []
        for msg in messages:
            role = msg.get("role")
            content = msg.get("content") or ""
            if role == "system":
                system_prompts.append(content)
            elif role in ("user", "assistant"):
                anthropic_messages.append({"role": role, "content": content})
            elif role == "tool":
                anthropic_messages.append({
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": msg.get("tool_call_id", ""),
                            "content": content,
                        }
                    ],
                })
        return "\n\n".join(system_prompts), anthropic_messages

    def _convert_tools(self, tools: list[dict] | None) -> list[dict] | None:
        if not tools:
            return None
        converted = []
        for t in tools:
            fn = t.get("function", {})
            converted.append({
                "name": fn.get("name"),
                "description": fn.get("description", ""),
                "input_schema": fn.get("parameters", {"type": "object"}),
            })
        return converted

    def stream(self, messages, *, model, temperature, max_tokens, tools=None) -> Iterator[StreamEvent]:
        system, formatted_messages = self._convert_messages(messages)
        payload = {
            "model": model or settings.anthropic_model,
            "messages": formatted_messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
        }
        if system:
            payload["system"] = system
        anthropic_tools = self._convert_tools(tools)
        if anthropic_tools:
            payload["tools"] = anthropic_tools

        with httpx.Client(timeout=30.0) as client:
            with client.stream("POST", f"{self.base_url}/v1/messages", headers=self.headers, json=payload) as resp:
                resp.raise_for_status()
                tool_calls: list[ToolCall] = []
                current_tool: dict = {}
                for line in resp.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    data_str = line[6:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    event_type = chunk.get("type")
                    if event_type == "content_block_delta":
                        delta = chunk.get("delta", {})
                        if delta.get("type") == "text_delta":
                            yield StreamEvent(type="text", text=delta.get("text", ""))
                        elif delta.get("type") == "input_json_delta":
                            current_tool["args_str"] = current_tool.get("args_str", "") + delta.get("partial_json", "")
                    elif event_type == "content_block_start":
                        block = chunk.get("content_block", {})
                        if block.get("type") == "tool_use":
                            current_tool = {"id": block.get("id"), "name": block.get("name"), "args_str": ""}
                    elif event_type == "content_block_stop" and current_tool:
                        try:
                            args = json.loads(current_tool.get("args_str") or "{}")
                        except json.JSONDecodeError:
                            args = {}
                        tool_calls.append(ToolCall(id=current_tool["id"], name=current_tool["name"], arguments=args))
                        current_tool = {}
                if tool_calls:
                    yield StreamEvent(type="tool_calls", tool_calls=tool_calls)

    async def astream(self, messages, *, model, temperature, max_tokens, tools=None) -> AsyncIterator[StreamEvent]:
        system, formatted_messages = self._convert_messages(messages)
        payload = {
            "model": model or settings.anthropic_model,
            "messages": formatted_messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
        }
        if system:
            payload["system"] = system
        anthropic_tools = self._convert_tools(tools)
        if anthropic_tools:
            payload["tools"] = anthropic_tools

        async with httpx.AsyncClient(timeout=30.0) as client:
            async with client.stream("POST", f"{self.base_url}/v1/messages", headers=self.headers, json=payload) as resp:
                resp.raise_for_status()
                tool_calls: list[ToolCall] = []
                current_tool: dict = {}
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data_str = line[6:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    event_type = chunk.get("type")
                    if event_type == "content_block_delta":
                        delta = chunk.get("delta", {})
                        if delta.get("type") == "text_delta":
                            yield StreamEvent(type="text", text=delta.get("text", ""))
                        elif delta.get("type") == "input_json_delta":
                            current_tool["args_str"] = current_tool.get("args_str", "") + delta.get("partial_json", "")
                    elif event_type == "content_block_start":
                        block = chunk.get("content_block", {})
                        if block.get("type") == "tool_use":
                            current_tool = {"id": block.get("id"), "name": block.get("name"), "args_str": ""}
                    elif event_type == "content_block_stop" and current_tool:
                        try:
                            args = json.loads(current_tool.get("args_str") or "{}")
                        except json.JSONDecodeError:
                            args = {}
                        tool_calls.append(ToolCall(id=current_tool["id"], name=current_tool["name"], arguments=args))
                        current_tool = {}
                if tool_calls:
                    yield StreamEvent(type="tool_calls", tool_calls=tool_calls)
