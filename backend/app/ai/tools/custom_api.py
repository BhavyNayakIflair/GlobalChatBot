from app.ai.tools.base import Tool, ToolContext
from app.integrations import custom_api, decrypt_integration_config
from app.models import Integration


class CustomApiTool(Tool):
    """Built dynamically from a `custom_api` integration; not in the static registry."""

    def __init__(self, integration: Integration):
        self.integration = integration
        self.config = decrypt_integration_config(integration.type, integration.config or {})
        self.name = custom_api.tool_name(self.config)
        self.label = integration.name or self.name
        self.description = self.config.get("description") or f"Call the {self.name} API."
        self.parameters = custom_api.tool_parameters(self.config)

    def run(self, ctx: ToolContext, **kwargs) -> dict:
        detail = custom_api.call_api_detailed(self.config, kwargs)
        if not detail.ok:
            return {
                "ok": False,
                "error": detail.error_message or "The service is unavailable right now.",
                "error_code": detail.error_code,
                "status_code": detail.status_code,
                "latency_ms": detail.latency_ms,
            }
        return {
            "ok": True,
            "data": detail.response_preview,
            "status_code": detail.status_code,
            "latency_ms": detail.latency_ms,
        }
