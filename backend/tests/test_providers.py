from types import SimpleNamespace

from app.ai.providers import MockProvider, NVIDIAProvider, get_provider, resolve_model_name
from app.core.config import settings


def test_nvidia_provider_builds_openai_compatible_chat_request(monkeypatch):
    monkeypatch.setattr(settings, "nvidia_api_key", "test-key")
    monkeypatch.setattr(settings, "nvidia_base_url", "https://integrate.api.nvidia.com/v1")
    provider = NVIDIAProvider()

    kwargs = provider._prepare_kwargs(
        [{"role": "user", "content": "Hello"}],
        model="nvidia/nemotron-3.5-bolt-e4b",
        temperature=0.2,
        max_tokens=1024,
    )

    assert provider.api_key == "test-key"
    assert provider.base_url == "https://integrate.api.nvidia.com/v1"
    assert kwargs["model"] == "nvidia/nemotron-3.5-bolt-e4b"
    assert kwargs["max_tokens"] == 1024
    assert kwargs["extra_body"] == {"chat_template_kwargs": {"enable_thinking": True}}
    assert "max_completion_tokens" not in kwargs


def test_nvidia_reasoning_without_answer_is_not_exposed_and_is_logged(caplog):
    class FakeCompletions:
        def create(self, **_kwargs):
            delta = SimpleNamespace(content=None, reasoning_content="private reasoning", tool_calls=None)
            choice = SimpleNamespace(delta=delta, finish_reason="length")
            return iter([SimpleNamespace(choices=[choice])])

    provider = NVIDIAProvider()
    provider.client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))

    events = list(provider.stream([], model="nvidia/test-model", temperature=0, max_tokens=10))

    assert events == []
    assert "finish_reason=length" in caplog.text
    assert "reasoning_only=True" in caplog.text
    assert "private reasoning" not in caplog.text


def test_configured_provider_does_not_silently_fall_back_to_mock(monkeypatch):
    monkeypatch.setattr(settings, "default_llm_provider", "nvidia")
    monkeypatch.setattr(settings, "enable_provider_fallback", True)
    monkeypatch.setattr("app.ai.providers.provider_has_key", lambda name: name == "nvidia")

    assert isinstance(get_provider(), NVIDIAProvider)


def test_retired_nvidia_model_override_uses_current_configured_model(monkeypatch):
    monkeypatch.setattr(settings, "nvidia_model", "nvidia/nemotron-3.5-bolt-e4b")

    assert resolve_model_name("nvidia", "nvidia/nemotron-3-super-120b-a12b") == (
        "nvidia/nemotron-3.5-bolt-e4b"
    )


def test_previous_nvidia_model_override_uses_current_configured_model(monkeypatch):
    monkeypatch.setattr(settings, "nvidia_model", "nvidia/nemotron-3.5-bolt-e4b")

    assert resolve_model_name("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b") == (
        "nvidia/nemotron-3.5-bolt-e4b"
    )


def test_current_custom_model_override_is_preserved():
    assert resolve_model_name("nvidia", "nvidia/custom-chat-model") == "nvidia/custom-chat-model"


def test_mock_is_used_only_when_no_provider_is_configured(monkeypatch):
    monkeypatch.setattr(settings, "default_llm_provider", "nvidia")
    monkeypatch.setattr(settings, "enable_provider_fallback", True)
    monkeypatch.setattr("app.ai.providers.provider_has_key", lambda _name: False)

    assert isinstance(get_provider(), MockProvider)
