from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class StreamEvent:
    """`text` events carry a delta; a single `tool_calls` event ends a turn that wants tools run."""

    type: str  # "text" | "tool_calls"
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


class LLMProvider(ABC):
    """Messages and tool specs use the OpenAI chat format; other providers convert internally."""

    name: str = "base"

    @abstractmethod
    def stream(
        self,
        messages: list[dict],
        *,
        model: str,
        temperature: float,
        max_tokens: int,
        tools: list[dict] | None = None,
    ) -> Iterator[StreamEvent]: ...

    async def astream(
        self,
        messages: list[dict],
        *,
        model: str,
        temperature: float,
        max_tokens: int,
        tools: list[dict] | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """Asynchronous stream. Providers can override for native async client streaming."""
        for event in self.stream(messages, model=model, temperature=temperature, max_tokens=max_tokens, tools=tools):
            yield event

