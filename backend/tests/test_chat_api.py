from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.ai.base import AIProvider, ConversationMessage, ModelMetadata, ProviderError
from app.ai import factory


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


def test_provider_failure_does_not_persist_assistant_response(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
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
    assert client.get(f"/api/chat/sessions/{session_id}").json()["messages"] == []


def test_ai_status_identifies_simulated_provider(client: TestClient) -> None:
    assert client.get("/api/ai/status").json() == {
        "provider": "mock", "model": "simulated-v1", "simulated": True, "ready": True
    }


def test_provider_rate_limit_and_outage_statuses_preserve_empty_history(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ai.base import ProviderRateLimitError, ProviderUnavailableError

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

    sid = create_session(client)
    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: ErrorProvider(ProviderRateLimitError("slow down", retry_after=3)))
    limited = client.post(f"/api/chat/sessions/{sid}/messages", json={"content": "question"})
    assert limited.status_code == 429 and limited.headers["retry-after"] == "3"
    assert limited.json()["detail"] == "slow down"
    monkeypatch.setattr("app.services.chat.get_ai_provider", lambda: ErrorProvider(ProviderUnavailableError("temporarily unavailable")))
    unavailable = client.post(f"/api/chat/sessions/{sid}/messages", json={"content": "question"})
    assert unavailable.status_code == 503
    assert client.get(f"/api/chat/sessions/{sid}").json()["messages"] == []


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
    sid = create_session(client)
    unconfirmed = client.post(f"/api/chat/sessions/{sid}/messages", json={"content": "safe synthetic question"})
    assert unconfirmed.status_code == 422 and calls == 0
    credential = client.post(f"/api/chat/sessions/{sid}/messages", json={
        "content": "token gsk_123456789012345678901234567890", "external_data_confirmed": True
    })
    assert credential.status_code == 422 and calls == 0
    accepted = client.post(f"/api/chat/sessions/{sid}/messages", json={
        "content": "public synthetic question", "external_data_confirmed": True
    })
    assert accepted.status_code == 200 and calls == 1


def test_missing_external_key_is_a_safe_configuration_error(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ai.factory import get_ai_provider
    from app.core.config import get_settings

    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    get_settings.cache_clear()
    get_ai_provider.cache_clear()
    sid = create_session(client)
    response = client.post(f"/api/chat/sessions/{sid}/messages", json={
        "content": "synthetic question", "external_data_confirmed": True
    })
    assert response.status_code == 503
    assert response.json()["detail"] == "Gemini is selected but GEMINI_API_KEY is not configured in the backend environment."
    assert client.get(f"/api/chat/sessions/{sid}").json()["messages"] == []
