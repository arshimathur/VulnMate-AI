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
