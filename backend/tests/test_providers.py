from app.ai.providers import MockProvider, NVIDIAProvider, get_provider
from app.core.config import settings


def test_nvidia_provider_builds_openai_compatible_chat_request(monkeypatch):
    monkeypatch.setattr(settings, "nvidia_api_key", "test-key")
    monkeypatch.setattr(settings, "nvidia_base_url", "https://integrate.api.nvidia.com/v1")
    provider = NVIDIAProvider()

    kwargs = provider._prepare_kwargs(
        [{"role": "user", "content": "Hello"}],
        model="nvidia/nemotron-3.5-lightning-30b-a3b",
        temperature=0.2,
        max_tokens=120,
    )

    assert provider.api_key == "test-key"
    assert provider.base_url == "https://integrate.api.nvidia.com/v1"
    assert kwargs["model"] == "nvidia/nemotron-3.5-lightning-30b-a3b"
    assert kwargs["max_tokens"] == 120
    assert "max_completion_tokens" not in kwargs


def test_configured_provider_does_not_silently_fall_back_to_mock(monkeypatch):
    monkeypatch.setattr(settings, "default_llm_provider", "nvidia")
    monkeypatch.setattr(settings, "enable_provider_fallback", True)
    monkeypatch.setattr("app.ai.providers.provider_has_key", lambda name: name == "nvidia")

    assert isinstance(get_provider(), NVIDIAProvider)


def test_mock_is_used_only_when_no_provider_is_configured(monkeypatch):
    monkeypatch.setattr(settings, "default_llm_provider", "nvidia")
    monkeypatch.setattr(settings, "enable_provider_fallback", True)
    monkeypatch.setattr("app.ai.providers.provider_has_key", lambda _name: False)

    assert isinstance(get_provider(), MockProvider)
