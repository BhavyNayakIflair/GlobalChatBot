from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.models import Chatbot, Conversation, Integration


@dataclass
class ToolContext:
    db: Session
    chatbot: Chatbot
    conversation: Conversation
    integrations: list[Integration] = field(default_factory=list)

    def integration(self, type_: str) -> Integration | None:
        return next((i for i in self.integrations if i.type == type_ and i.is_enabled), None)


class Tool(ABC):
    """A function the LLM may call. Subclass, fill in the attributes and decorate with @register."""

    name: str
    label: str = ""  # human-friendly name for the admin UI
    description: str
    parameters: dict = {"type": "object", "properties": {}}
    requires_integration: str | None = None  # tool is hidden until this integration is enabled

    def is_available(self, ctx: ToolContext) -> bool:
        return self.requires_integration is None or ctx.integration(self.requires_integration) is not None

    def spec(self) -> dict:
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }

    @abstractmethod
    def run(self, ctx: ToolContext, **kwargs) -> dict:
        """Execute and return a JSON-serialisable result that is sent back to the model."""
