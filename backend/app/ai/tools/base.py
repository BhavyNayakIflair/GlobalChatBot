from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.models import Chatbot, Conversation, Integration
from app.models import IntegrationCall


@dataclass
class ToolContext:
    db: Session
    chatbot: Chatbot
    conversation: Conversation
    integrations: list[Integration] = field(default_factory=list)

    def integration(self, type_: str) -> Integration | None:
        return next((i for i in self.integrations if i.type == type_ and i.is_enabled), None)

    def record_call(self, integration: Integration | None, api_name: str, status: str = "success", **kwargs) -> None:
        if not integration:
            return
        self.db.add(IntegrationCall(
            chatbot_id=self.chatbot.id,
            conversation_id=self.conversation.id,
            integration_id=integration.id,
            integration_type=integration.type,
            integration_name=integration.name or integration.type,
            crm_type=(integration.config or {}).get("crm_type", ""),
            api_name=api_name,
            status=status,
            status_code=kwargs.get("status_code"),
            latency_ms=kwargs.get("latency_ms"),
            error_code=kwargs.get("error_code", ""),
            request_meta=kwargs.get("request_meta", {}),
            response_meta=kwargs.get("response_meta", {}),
            error_message=kwargs.get("error_message", ""),
        ))
        self.db.commit()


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
