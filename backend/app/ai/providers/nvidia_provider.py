"""NVIDIA NIM provider.

NVIDIA's hosted/free endpoints implement the OpenAI Chat Completions
protocol, so this provider reuses the hardened OpenAI-compatible streaming
implementation while keeping NVIDIA's credential and endpoint isolated in
settings.
"""

from app.ai.providers.openai_provider import OpenAIProvider
from app.core.config import settings


class NVIDIAProvider(OpenAIProvider):
    name = "nvidia"
    api_key_setting = "nvidia_api_key"
    base_url_setting = "nvidia_base_url"

    def _prepare_kwargs(self, messages, *, model, temperature, max_tokens, tools=None) -> dict:
        kwargs = super()._prepare_kwargs(
            messages, model=model, temperature=temperature, max_tokens=max_tokens, tools=tools
        )
        kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": settings.nvidia_enable_thinking}}
        return kwargs
