from abc import ABC, abstractmethod
from collections.abc import Iterator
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
