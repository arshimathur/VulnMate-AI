from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.ai.base import AIProvider, ConversationMessage, ModelMetadata, ProviderError
from app.ai.groq import GroqProvider
from app.ai import factory
from app.db.session import get_db
from app.main import app
from app.models.chat import ChatMessage, ChatSession


def create_session(client: TestClient, mode: str = "beginner") -> str:
    response = client.post("/api/chat/sessions", json={"mode": mode})
    assert response.status_code == 201
    return response.json()["id"]


def test_session_create_list_retrieve_message_and_delete(client: TestClient) -> None:
    session_id = create_session(client, "expert")
    message = client.post(f"/api/chat/sessions/{session_id}/messages", json={"content": "What is TLS?"})
    assert message.status_code == 200
    data = message.json()
    assert data["mode"] == "expert"
    assert [item["role"] for item in data["messages"]] == ["user", "assistant"]
    assert all(item["session_id"] == session_id for item in data["messages"])
    assert "SIMULATED MOCK RESPONSE" in data["messages"][1]["content"]
    assert data["messages"][1]["provider"] == "mock"
    assert client.get(f"/api/chat/sessions/{session_id}").json()["messages"][0]["content"] == "What is TLS?"
    assert len(client.get("/api/chat/sessions").json()) == 1
    assert client.delete(f"/api/chat/sessions/{session_id}").status_code == 204
    assert client.get(f"/api/chat/sessions/{session_id}").status_code == 404


def test_messages_are_isolated_between_sessions(client: TestClient) -> None:
    first, second = create_session(client), create_session(client)
    client.post(f"/api/chat/sessions/{first}/messages", json={"content": "Private first conversation"})
    response = client.get(f"/api/chat/sessions/{second}")
    assert response.status_code == 200 and response.json()["messages"] == []
    assert client.post(f"/api/chat/sessions/{second}/messages", json={"content": "Second"}).status_code == 200
    assert all(row["session_id"] == second for row in client.get(f"/api/chat/sessions/{second}").json()["messages"])


def test_invalid_requests_and_nonexistent_sessions(client: TestClient) -> None:
    assert client.post("/api/chat/sessions", json={"mode": "unsafe"}).status_code == 422
    session_id = create_session(client)
    assert client.post(f"/api/chat/sessions/{session_id}/messages", json={"role": "assistant", "content": "fake"}).status_code == 422
    assert client.post(f"/api/chat/sessions/{session_id}/messages", json={"content": ""}).status_code == 422
    assert client.post(f"/api/chat/sessions/{session_id}/messages", json={"content": "x" * 8001}).status_code == 422
    missing = str(uuid4())
    assert client.get(f"/api/chat/sessions/{missing}").status_code == 404
    assert client.delete(f"/api/chat/sessions/{missing}").status_code == 404
    assert client.post(f"/api/chat/sessions/{missing}/messages", json={"content": "hello"}).status_code == 404
    assert client.get("/api/chat/sessions/not-a-uuid").status_code == 422


@pytest.mark.parametrize("title", [
    "api_key=synthetic-api-key-value-123",
    "AKIAIOSFODNN7EXAMPLE",
    "password=syntheticpass123",
    "token=synthetictoken123",
    "gsk_123456789012345678901234567890",
])
def test_credential_shaped_titles_are_rejected_without_persistence_or_echo(
    client: TestClient, caplog: pytest.LogCaptureFixture, title: str
) -> None:
    response = client.post("/api/chat/sessions", json={"title": title, "mode": "beginner"})
    assert response.status_code == 422
    assert title not in response.text
    assert "Conversation title is invalid." in response.text
    assert title not in caplog.text
    assert client.get("/api/chat/sessions").json() == []

    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        assert db.query(ChatSession).count() == 0
    finally:
        generator.close()


def test_legitimate_conversation_title_is_preserved(client: TestClient) -> None:
    title = "Quarterly application security review"
    created = client.post("/api/chat/sessions", json={"title": title, "mode": "expert"})
    assert created.status_code == 201
    assert created.json()["title"] == title
    listed = client.get("/api/chat/sessions")
    assert listed.status_code == 200 and listed.json()[0]["title"] == title


def test_historical_credential_title_is_redacted_in_all_session_responses(client: TestClient) -> None:
    from uuid import UUID

    secret_title = "password=historical-synthetic-secret-123"
    session_id = UUID(create_session(client))
    workspace_id = UUID(client.headers["X-Workspace-ID"])
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        session = db.get(ChatSession, session_id)
        session.title = secret_title
        db.commit()
    finally:
        generator.close()

    marker = "[Potential credential redacted]"
    listed = client.get("/api/chat/sessions")
    retrieved = client.get(f"/api/chat/sessions/{session_id}")
    messaged = client.post(
        f"/api/chat/sessions/{session_id}/messages", json={"content": "safe synthetic follow-up"}
    )
    assert listed.status_code == retrieved.status_code == messaged.status_code == 200
    assert listed.json()[0]["title"] == marker
    assert retrieved.json()["title"] == marker
    assert messaged.json()["title"] == marker
    assert secret_title not in listed.text + retrieved.text + messaged.text

    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        stored = db.get(ChatSession, session_id)
        assert stored.title == secret_title
        assert stored.workspace_id == workspace_id
    finally:
        generator.close()


def test_history_is_passed_chronologically(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[ConversationMessage] = []

    class CaptureProvider(AIProvider):
        @property
        def metadata(self) -> ModelMetadata:
            return ModelMetadata("mock", "capture", True)

        async def generate(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> str:
            captured.extend(messages)
            return "[SIMULATED MOCK RESPONSE] captured"

        async def _stream(self, text: str):
            yield text

        def stream(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str):
            return self._stream("test")

    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: CaptureProvider())
    session_id = create_session(client)
    client.post(f"/api/chat/sessions/{session_id}/messages", json={"content": "first"})
    client.post(f"/api/chat/sessions/{session_id}/messages", json={"content": "second"})
    assert [(item.role, item.content) for item in captured[-3:]] == [
        ("user", "first"), ("assistant", "[SIMULATED MOCK RESPONSE] captured"), ("user", "second")
    ]


def test_provider_failure_does_not_persist_messages_or_empty_session(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    class FailedProvider(AIProvider):
        @property
        def metadata(self) -> ModelMetadata:
            return ModelMetadata("mock", "failed", True)

        async def generate(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> str:
            raise ProviderError("generation unavailable")

        async def _stream(self, text: str):
            yield text

        def stream(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str):
            return self._stream("test")

    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: FailedProvider())
    session_id = create_session(client)
    response = client.post(f"/api/chat/sessions/{session_id}/messages", json={"content": "question"})
    assert response.status_code == 502
    assert client.get(f"/api/chat/sessions/{session_id}").status_code == 404


def test_provider_failure_preserves_existing_session_history(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    session_id = create_session(client)
    first = client.post(f"/api/chat/sessions/{session_id}/messages", json={"content": "saved question"})
    assert first.status_code == 200

    class FailedProvider(AIProvider):
        @property
        def metadata(self) -> ModelMetadata:
            return ModelMetadata("gemini", "failed", False)

        async def generate(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> str:
            raise ProviderError("generation unavailable")

        async def _stream(self, text: str):
            yield text

        def stream(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str):
            return self._stream("")

    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: FailedProvider())
    failed = client.post(f"/api/chat/sessions/{session_id}/messages", json={
        "content": "question that fails", "external_data_confirmed": True
    })
    assert failed.status_code == 502
    history = client.get(f"/api/chat/sessions/{session_id}")
    assert history.status_code == 200
    assert [message["role"] for message in history.json()["messages"]] == ["user", "assistant"]
    assert history.json()["messages"][0]["content"] == "saved question"
    assert history.json()["messages"][1]["provider"] == "mock"


def test_ai_status_identifies_simulated_provider(client: TestClient) -> None:
    assert client.get("/api/ai/status").json() == {
        "provider": "mock", "model": "simulated-v1", "simulated": True, "ready": True
    }


def test_provider_rate_limit_and_outage_statuses_preserve_empty_history(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ai.base import ProviderQuotaExceededError, ProviderRateLimitError, ProviderUnavailableError
    from app.ai.mock_provider import MockProvider

    class ErrorProvider(AIProvider):
        def __init__(self, error):
            self.error = error

        @property
        def metadata(self) -> ModelMetadata:
            return ModelMetadata("mock", "failure-test", True)

        async def generate(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> str:
            raise self.error

        async def _stream(self, text: str):
            yield text

        def stream(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str):
            return self._stream("")

    limited_sid = create_session(client)
    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: ErrorProvider(ProviderRateLimitError("slow down", retry_after=3)))
    limited = client.post(f"/api/chat/sessions/{limited_sid}/messages", json={"content": "question"})
    assert limited.status_code == 429 and limited.headers["retry-after"] == "3"
    assert limited.json()["detail"] == "slow down"
    assert client.get(f"/api/chat/sessions/{limited_sid}").status_code == 404

    otpm_sid = create_session(client)
    otpm_error = ProviderRateLimitError(
        "The Groq output-token-per-minute limit was reached. Please wait before trying again.",
        retry_after=90, dimension="otpm",
    )
    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: ErrorProvider(otpm_error))
    otpm = client.post(f"/api/chat/sessions/{otpm_sid}/messages", json={"content": "retry after cooldown"})
    assert otpm.status_code == 429
    assert otpm.headers["retry-after"] == "90"
    assert otpm.headers["x-ai-error-code"] == "provider_rate_limited_otpm"
    assert otpm.json()["detail"] == otpm_error.public_message

    unavailable_sid = create_session(client)
    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: ErrorProvider(ProviderUnavailableError("temporarily unavailable")))
    unavailable = client.post(f"/api/chat/sessions/{unavailable_sid}/messages", json={"content": "question"})
    assert unavailable.status_code == 503
    assert client.get(f"/api/chat/sessions/{unavailable_sid}").status_code == 404

    quota_sid = create_session(client)
    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: ErrorProvider(ProviderQuotaExceededError()))
    quota = client.post(f"/api/chat/sessions/{quota_sid}/messages", json={"content": "quota-limited question"})
    assert quota.status_code == 429
    assert "quota appears exhausted" in quota.json()["detail"]
    assert client.get(f"/api/chat/sessions/{quota_sid}").status_code == 404

    saved_sid = create_session(client)
    monkeypatch.setattr("app.services.chat.get_ai_provider", MockProvider)
    first = client.post(f"/api/chat/sessions/{saved_sid}/messages", json={"content": "already saved question"})
    assert first.status_code == 200
    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: ErrorProvider(ProviderRateLimitError("temporary limit")))
    failed = client.post(f"/api/chat/sessions/{saved_sid}/messages", json={"content": "recoverable draft question"})
    assert failed.status_code == 429
    history = client.get(f"/api/chat/sessions/{saved_sid}")
    assert history.status_code == 200
    messages = history.json()["messages"]
    assert len(messages) == 2
    assert messages[0]["role"] == "user" and messages[0]["content"] == "already saved question"
    assert messages[1]["role"] == "assistant"


def test_groq_retry_then_success_persists_one_user_and_assistant_pair(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ai import base

    class TemporaryRateLimit(Exception):
        status_code = 429
        response = SimpleNamespace(status_code=429, headers={"retry-after": "1"})
        body = {"error": {"type": "tokens", "code": "rate_limit_exceeded", "message": "Temporary TPM limit"}}

    class Completions:
        def __init__(self):
            self.calls = 0

        async def create(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise TemporaryRateLimit()
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="One generated answer."))])

    async def no_wait(_delay):
        return None

    monkeypatch.setattr(base.asyncio, "sleep", no_wait)
    completions = Completions()
    provider = GroqProvider(
        api_key="synthetic-test-key", model="groq-test-model", max_retries=1,
        client=SimpleNamespace(chat=SimpleNamespace(completions=completions)),
    )
    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: provider)
    session_id = create_session(client)
    response = client.post(f"/api/chat/sessions/{session_id}/messages", json={
        "content": "A retryable synthetic question.", "external_data_confirmed": True,
    })

    assert response.status_code == 200
    assert completions.calls == 2
    messages = response.json()["messages"]
    assert [(message["role"], message["content"]) for message in messages] == [
        ("user", "A retryable synthetic question."), ("assistant", "One generated answer."),
    ]
    assert all(message["provider"] == "groq" for message in messages)


def test_groq_second_sql_injection_prompt_sends_capped_bounded_history_and_preserves_messages(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    class OutputTokenRateLimit(Exception):
        status_code = 429
        response = SimpleNamespace(status_code=429, headers={"retry-after": "10"})
        body = {"error": {"type": "tokens", "code": "rate_limit_exceeded", "message": "Output tokens per minute (OTPM) limit; synthetic private detail"}}

    class Completions:
        def __init__(self):
            self.requests = []

        async def create(self, **kwargs):
            self.requests.append(kwargs)
            if len(self.requests) == 2:
                raise OutputTokenRateLimit()
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Use parameterized queries."))])

    completions = Completions()
    provider = GroqProvider(
        api_key="synthetic-test-key-never-logged", model="qwen/qwen3.8-27b",
        max_output_tokens=2048, max_retries=1,
        client=SimpleNamespace(chat=SimpleNamespace(completions=completions)),
    )
    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: provider)
    session_id = create_session(client, "beginner")
    first_prompt = "Explain SQL injection in simple terms."
    second_prompt = "How can developers prevent SQL injection?"

    with caplog.at_level("INFO", logger="app.ai.groq"):
        first = client.post(f"/api/chat/sessions/{session_id}/messages", json={
            "content": first_prompt, "external_data_confirmed": True,
        })
        second = client.post(f"/api/chat/sessions/{session_id}/messages", json={
            "content": second_prompt, "external_data_confirmed": True,
        })

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["detail"] == "The Groq output-token-per-minute limit was reached. Please wait before trying again."
    assert len(completions.requests) == 2  # one request per submitted prompt; no retry for Retry-After: 10
    for request in completions.requests:
        assert request["model"] == "qwen/qwen3.8-27b"
        assert request["max_tokens"] == 900
        assert request["max_tokens"] <= 900
        assert request["temperature"] == 0.2

    second_messages = completions.requests[1]["messages"]
    assert [item["role"] for item in second_messages] == ["system", "user", "assistant", "user"]
    assert second_messages[1]["content"] == first_prompt
    assert second_messages[2]["content"] == "Use parameterized queries."
    assert second_messages[3]["content"] == second_prompt

    history = client.get(f"/api/chat/sessions/{session_id}").json()["messages"]
    assert [(item["role"], item["content"]) for item in history] == [
        ("user", first_prompt), ("assistant", "Use parameterized queries."),
    ]
    started = [record for record in caplog.records if getattr(record, "message", "").startswith("AI provider request started")]
    failures = [record for record in caplog.records if getattr(record, "message", "").startswith("AI provider request failed")]
    assert len(started) == 2
    assert len(failures) == 1
    assert all(record.provider_model_id == "qwen/qwen3.8-27b" for record in started + failures)
    assert all(record.max_tokens == 900 and record.retry_count == 0 for record in started + failures)
    assert failures[0].upstream_http_status == 429
    assert failures[0].normalized_error_category == "provider_rate_limited_otpm"
    assert failures[0].provider_error_code == "rate_limit_exceeded"
    for sensitive in (first_prompt, second_prompt, "synthetic private detail", "synthetic-test-key-never-logged"):
        assert sensitive not in caplog.text


def test_outbound_context_is_bounded_without_truncating_saved_history(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("AI_MAX_HISTORY_MESSAGES", "2")
    get_settings.cache_clear()
    received: list[list[ConversationMessage]] = []

    class HistoryProvider(AIProvider):
        @property
        def metadata(self) -> ModelMetadata:
            return ModelMetadata("mock", "history-test", True)

        async def generate(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> str:
            received.append(messages)
            return "[SIMULATED MOCK RESPONSE] answer"

        async def _stream(self, text: str):
            yield text

        def stream(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str):
            return self._stream("")

    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: HistoryProvider())
    sid = create_session(client)
    for content in ("one", "two", "three"):
        assert client.post(f"/api/chat/sessions/{sid}/messages", json={"content": content}).status_code == 200
    assert [(message.role, message.content) for message in received[-1]] == [
        ("user", "two"), ("assistant", "[SIMULATED MOCK RESPONSE] answer"), ("user", "three")
    ]
    assert len(client.get(f"/api/chat/sessions/{sid}").json()["messages"]) == 6


def test_external_provider_requires_confirmation_and_rejects_detected_credentials(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0

    class LiveProvider(AIProvider):
        @property
        def metadata(self) -> ModelMetadata:
            return ModelMetadata("gemini", "test-model", False)

        async def generate(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> str:
            nonlocal calls
            calls += 1
            return "A real provider answer"

        async def _stream(self, text: str):
            yield text

        def stream(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str):
            return self._stream("")

    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: LiveProvider())
    unconfirmed_sid = create_session(client)
    unconfirmed = client.post(f"/api/chat/sessions/{unconfirmed_sid}/messages", json={"content": "safe synthetic question"})
    assert unconfirmed.status_code == 422 and calls == 0
    credential_sid = create_session(client)
    credential = client.post(f"/api/chat/sessions/{credential_sid}/messages", json={
        "content": "token gsk_123456789012345678901234567890", "external_data_confirmed": True
    })
    assert credential.status_code == 422 and calls == 0
    assert client.get(f"/api/chat/sessions/{credential_sid}").status_code == 404
    accepted_sid = create_session(client)
    accepted = client.post(f"/api/chat/sessions/{accepted_sid}/messages", json={
        "content": "public synthetic question", "external_data_confirmed": True
    })
    assert accepted.status_code == 200 and calls == 1


@pytest.mark.parametrize(("provider_name", "simulated"), [("mock", True), ("gemini", False)])
def test_aws_credential_is_blocked_before_provider_and_persistence(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, provider_name: str, simulated: bool
) -> None:
    calls = 0

    class SpyProvider(AIProvider):
        @property
        def metadata(self) -> ModelMetadata:
            return ModelMetadata(provider_name, "offline-test", simulated)

        async def generate(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> str:
            nonlocal calls
            calls += 1
            return "unexpected response"

        async def _stream(self, text: str):
            yield text

        def stream(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str):
            return self._stream("")

    if simulated:
        from app.ai.mock_provider import MockProvider

        provider = MockProvider()

        async def count_mock_generation(*, system_prompt: str, messages: list[ConversationMessage], mode: str) -> str:
            nonlocal calls
            calls += 1
            return "unexpected response"

        monkeypatch.setattr(provider, "generate", count_mock_generation)
        assert provider_name == provider.metadata.provider
    else:
        provider = SpyProvider()
    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: provider)
    session_id = create_session(client)
    secret = "AKIAIOSFODNN7EXAMPLE"
    response = client.post(f"/api/chat/sessions/{session_id}/messages", json={
        "content": f"Please inspect this test value: {secret}",
        "external_data_confirmed": True,
    })

    assert response.status_code == 422
    assert response.json()["detail"] == "Potential credentials were detected. Remove sensitive values before sending this message."
    assert secret not in response.text
    assert calls == 0
    assert client.get(f"/api/chat/sessions/{session_id}").status_code == 404


def test_historical_credential_blocks_outbound_request_and_is_redacted(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from uuid import UUID

    calls = 0

    class SpyLiveProvider(AIProvider):
        @property
        def metadata(self) -> ModelMetadata:
            return ModelMetadata("groq", "offline-test", False)

        async def generate(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> str:
            nonlocal calls
            calls += 1
            return "unexpected response"

        async def _stream(self, text: str):
            yield text

        def stream(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str):
            return self._stream("")

    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: SpyLiveProvider())
    session_id = create_session(client)
    secret = "ASIA1234567890ABCDEF"

    db_generator = app.dependency_overrides[get_db]()
    db = next(db_generator)
    try:
        db.add(ChatMessage(
            session_id=UUID(session_id), role="user", content=f"old value {secret}",
            provider="mock", model="legacy",
        ))
        db.commit()
    finally:
        db_generator.close()

    response = client.post(f"/api/chat/sessions/{session_id}/messages", json={
        "content": "safe follow-up question", "external_data_confirmed": True,
    })
    assert response.status_code == 422
    assert secret not in response.text
    assert "Potential credentials were detected" in response.text
    assert calls == 0

    history = client.get(f"/api/chat/sessions/{session_id}")
    assert history.status_code == 200
    assert secret not in history.text
    assert history.json()["messages"][0]["content"] == "[Potential credential redacted]"
    assert len(history.json()["messages"]) == 1


def test_missing_external_key_is_a_safe_configuration_error(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ai.factory import get_ai_provider
    from app.core.config import get_settings

    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    get_ai_provider.cache_clear()
    sid = create_session(client)
    response = client.post(f"/api/chat/sessions/{sid}/messages", json={
        "content": "synthetic question", "external_data_confirmed": True
    })
    assert response.status_code == 503
    assert response.json()["detail"] == "Gemini is selected but GEMINI_API_KEY is not configured in the backend environment."
    assert client.get(f"/api/chat/sessions/{sid}").status_code == 404
