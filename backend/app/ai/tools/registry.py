from app.ai.tools.base import Tool, ToolContext

_REGISTRY: dict[str, Tool] = {}


def register(cls: type[Tool]) -> type[Tool]:
    _REGISTRY[cls.name] = cls()
    return cls


def builtin_tools() -> list[Tool]:
    return list(_REGISTRY.values())


def tools_for(ctx: ToolContext) -> dict[str, Tool]:
    """Tools the chatbot has enabled and whose required integration is configured, plus custom API tools."""
    from app.ai.tools.custom_api import CustomApiTool

    tools = {
        name: tool
        for name, tool in _REGISTRY.items()
        if name in (ctx.chatbot.enabled_tools or []) and tool.is_available(ctx)
    }
    for integration in ctx.integrations:
        if integration.type == "custom_api" and integration.is_enabled:
            tool = CustomApiTool(integration)
            tools[tool.name] = tool
    return tools
