import asyncio
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.ai.base import (
    ConversationMessage,
    ProviderAuthenticationError,
    ProviderRateLimitError,
    ProviderUnavailableError,
    normalize_provider_exception,
)
from app.ai.factory import get_ai_provider, provider_status
from app.core.config import Settings, get_settings
from app.ai.gemini import GeminiProvider
from app.ai.groq import GroqProvider, _upstream_http_status


class FakeGeminiModels:
    def __init__(self, response=None, error=None):
        self.response = response or SimpleNamespace(text="Gemini answer")
        self.error = error
        self.kwargs = None

    async def generate_content(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return self.response


class FakeGroqCompletions:
    def __init__(self, response=None, error=None):
        self.response = response or SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Groq answer"))])
        self.error = error
        self.kwargs = None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return self.response


def test_gemini_adapter_maps_system_and_chronological_history() -> None:
    models = FakeGeminiModels()
    provider = GeminiProvider(api_key="test-only", model="test-model", client=SimpleNamespace(aio=SimpleNamespace(models=models)))
    answer = asyncio.run(provider.generate(
        system_prompt="defensive mentor",
        messages=[ConversationMessage("user", "first"), ConversationMessage("assistant", "reply"), ConversationMessage("user", "second")],
        mode="expert",
    ))
    assert answer == "Gemini answer"
    assert models.kwargs["config"].system_instruction == "defensive mentor"
    assert [item["role"] for item in models.kwargs["contents"]] == ["user", "model", "user"]
    assert provider.metadata.model == "test-model" and not provider.metadata.simulated


def test_gemini_error_logs_sanitized_structured_diagnostics(caplog) -> None:
    api_key = "fake-key-must-not-be-logged"
    prompt = "synthetic private prompt must not be logged"

    class FakeSDKError(Exception):
        status_code = 503

        def __str__(self):
            return f"{prompt}; authorization={api_key}; raw provider body"

    provider = GeminiProvider(
        api_key=api_key,
        model="gemini-test-model",
        client=SimpleNamespace(aio=SimpleNamespace(models=FakeGeminiModels(error=FakeSDKError()))),
    )
    with caplog.at_level("WARNING", logger="app.ai.gemini"):
        with pytest.raises(ProviderUnavailableError) as error:
            asyncio.run(provider.generate(
                system_prompt="synthetic system prompt",
                messages=[ConversationMessage("user", prompt)],
                mode="beginner",
            ))

    assert error.value.status_code == 503
    assert error.value.error_code == "provider_unavailable"
    assert len(caplog.records) == 1
    record = caplog.records[0]
    assert record.provider_name == "gemini"
    assert record.provider_model_id == "gemini-test-model"
    assert record.upstream_http_status == 503
    assert record.normalized_error_category == "provider_unavailable"
    UUID(record.request_id)
    for sensitive in (api_key, prompt, "raw provider body", "authorization"):
        assert sensitive not in caplog.text


def test_gemini_error_without_upstream_status_logs_none(caplog) -> None:
    raw_detail = "internal request data must not be logged"
    provider = GeminiProvider(
        api_key="fake-key",
        model="gemini-test-model",
        client=SimpleNamespace(aio=SimpleNamespace(models=FakeGeminiModels(error=RuntimeError(raw_detail)))),
    )
    with caplog.at_level("WARNING", logger="app.ai.gemini"):
        with pytest.raises(Exception):
            asyncio.run(provider.generate(
                system_prompt="system content must not be logged",
                messages=[ConversationMessage("user", "prompt must not be logged")],
                mode="beginner",
            ))

    assert len(caplog.records) == 1
    assert caplog.records[0].upstream_http_status is None
    assert caplog.records[0].normalized_error_category == "provider_invalid_response"
    for sensitive in (raw_detail, "system content must not be logged", "prompt must not be logged"):
        assert sensitive not in caplog.text


def test_groq_adapter_maps_system_and_history() -> None:
    completions = FakeGroqCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    provider = GroqProvider(api_key="test-only", model="test-model", client=client)
    answer = asyncio.run(provider.generate(
        system_prompt="expert policy",
        messages=[ConversationMessage("user", "question"), ConversationMessage("assistant", "answer")],
        mode="expert",
    ))
    assert answer == "Groq answer"
    assert completions.kwargs["messages"] == [
        {"role": "system", "content": "expert policy"},
        {"role": "user", "content": "question"},
        {"role": "assistant", "content": "answer"},
    ]
    assert completions.kwargs["model"] == "test-model"


def test_groq_error_logs_sanitized_structured_diagnostics(caplog) -> None:
    api_key = "fake-groq-key-must-not-be-logged"
    prompt = "synthetic Groq prompt must not be logged"

    class FakeSDKError(Exception):
        status_code = 429
        response = SimpleNamespace(status_code=429, headers={"retry-after": "10"})

        def __str__(self):
            return f"{prompt}; authorization={api_key}; raw provider body"

    completions = FakeGroqCompletions(error=FakeSDKError())
    provider = GroqProvider(
        api_key=api_key,
        model="groq-test-model",
        max_retries=0,
        client=SimpleNamespace(chat=SimpleNamespace(completions=completions)),
    )
    with caplog.at_level("WARNING", logger="app.ai.groq"):
        with pytest.raises(ProviderRateLimitError) as error:
            asyncio.run(provider.generate(
                system_prompt="synthetic system prompt",
                messages=[ConversationMessage("user", prompt)],
                mode="expert",
            ))

    assert error.value.status_code == 429
    assert error.value.error_code == "provider_rate_limited"
    assert len(caplog.records) == 1
    record = caplog.records[0]
    assert record.provider_name == "groq"
    assert record.provider_model_id == "groq-test-model"
    assert record.upstream_http_status == 429
    assert record.normalized_error_category == "provider_rate_limited"
    UUID(record.request_id)
    for sensitive in (api_key, prompt, "raw provider body", "authorization"):
        assert sensitive not in caplog.text


def test_groq_error_without_upstream_status_logs_none(caplog) -> None:
    raw_detail = "internal request content must not be logged"
    provider = GroqProvider(
        api_key="fake-key",
        model="groq-test-model",
        client=SimpleNamespace(chat=SimpleNamespace(completions=FakeGroqCompletions(error=RuntimeError(raw_detail)))),
    )
    with caplog.at_level("WARNING", logger="app.ai.groq"):
        with pytest.raises(Exception):
            asyncio.run(provider.generate(
                system_prompt="system content must not be logged",
                messages=[ConversationMessage("user", "prompt must not be logged")],
                mode="beginner",
            ))

    assert len(caplog.records) == 1
    assert caplog.records[0].upstream_http_status is None
    assert caplog.records[0].normalized_error_category == "provider_invalid_response"
    for sensitive in (raw_detail, "system content must not be logged", "prompt must not be logged"):
        assert sensitive not in caplog.text


def test_application_error_status_is_not_reported_as_upstream_status() -> None:
    app_error = ProviderRateLimitError("normalized application error")
    assert app_error.status_code == 429
    assert _upstream_http_status(app_error) is None


@pytest.mark.parametrize(("status", "error_type"), [
    (401, ProviderAuthenticationError), (403, ProviderAuthenticationError),
    (429, ProviderRateLimitError), (500, ProviderUnavailableError), (503, ProviderUnavailableError),
])
def test_provider_errors_are_normalized(status, error_type) -> None:
    class FakeSDKError(Exception):
        def __init__(self, code):
            self.status_code = code
            self.response = SimpleNamespace(headers={"retry-after": "2"})

    normalized = normalize_provider_exception("test", FakeSDKError(status))
    assert isinstance(normalized, error_type)
    assert "test-only" not in normalized.public_message
    if status == 429:
        assert normalized.retry_after == 2


def test_missing_provider_key_reports_safe_not_configured_status(monkeypatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    get_ai_provider.cache_clear()
    with pytest.raises(Exception, match="GEMINI_API_KEY"):
        get_ai_provider()
    metadata, ready = provider_status(get_settings())
    assert metadata.provider == "gemini" and metadata.model == "gemini-3.8-flash"
    assert ready is False


def test_factory_selects_mock_by_default_without_keys(monkeypatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    get_settings.cache_clear()
    get_ai_provider.cache_clear()
    provider = get_ai_provider()
    assert provider.metadata.provider == "mock" and provider.metadata.simulated
    assert provider_status(Settings(ai_provider="mock"))[1] is True


def test_credential_errors_do_not_expose_provider_details() -> None:
    error = normalize_provider_exception("Gemini", RuntimeError("GEMINI_API_KEY=do-not-print"))
    assert "do-not-print" not in error.public_message


def test_ai_status_reports_unconfigured_provider_without_secret(client, monkeypatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.8-flash")
    get_settings.cache_clear()
    get_ai_provider.cache_clear()
    response = client.get("/api/ai/status")
    assert response.status_code == 200
    assert response.json() == {
        "provider": "gemini", "model": "gemini-3.8-flash", "simulated": False, "ready": False
    }
