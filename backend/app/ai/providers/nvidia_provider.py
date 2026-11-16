"""NVIDIA NIM provider.

NVIDIA's hosted/free endpoints implement the OpenAI Chat Completions
protocol, so this provider reuses the hardened OpenAI-compatible streaming
implementation while keeping NVIDIA's credential and endpoint isolated in
settings.
"""

from app.ai.providers.openai_provider import OpenAIProvider


class NVIDIAProvider(OpenAIProvider):
    name = "nvidia"
    api_key_setting = "nvidia_api_key"
    base_url_setting = "nvidia_base_url"
