from app.ai.tools.base import Tool, ToolContext
from app.integrations import custom_api
from app.models import Integration


class CustomApiTool(Tool):
    """Built dynamically from a `custom_api` integration; not in the static registry."""

    def __init__(self, integration: Integration):
        self.config = integration.config or {}
        self.name = custom_api.tool_name(self.config)
        self.label = integration.name or self.name
        self.description = self.config.get("description") or f"Call the {self.name} API."
        self.parameters = custom_api.tool_parameters(self.config)

    def run(self, ctx: ToolContext, **kwargs) -> dict:
        return custom_api.call_api(self.config, kwargs)
