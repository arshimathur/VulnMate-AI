import asyncio

from app.ai.factory import get_ai_provider
from app.ai.base import ConversationMessage
from app.ai.prompts import get_system_prompt


def test_factory_returns_simulated_provider() -> None:
    provider = get_ai_provider()
    assert provider.metadata.provider == "mock"
    assert provider.metadata.simulated is True


def test_mock_answers_beginner_and_expert_questions() -> None:
    provider = get_ai_provider()
    beginner = asyncio.run(provider.generate(
        system_prompt=get_system_prompt("beginner"),
        messages=[ConversationMessage(role="user", content="What is phishing?")], mode="beginner",
    ))
    expert = asyncio.run(provider.generate(
        system_prompt=get_system_prompt("expert"),
        messages=[ConversationMessage(role="user", content="Explain input validation")], mode="expert",
    ))
    assert "SIMULATED MOCK RESPONSE" in beginner and "phishing" in beginner
    assert "SIMULATED MOCK RESPONSE" in expert and "input validation" in expert
    assert "analogies" in get_system_prompt("beginner")
    assert "CWE" in get_system_prompt("expert")
