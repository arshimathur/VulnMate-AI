from collections.abc import AsyncIterator

from app.ai.base import AIProvider, ConversationMessage, ModelMetadata


class MockProvider(AIProvider):
    """Deterministic offline provider. Every answer is explicitly simulated."""

    @property
    def metadata(self) -> ModelMetadata:
        return ModelMetadata(provider="mock", model="simulated-v1", simulated=True)

    async def generate(
        self, *, system_prompt: str, messages: list[ConversationMessage], mode: str
    ) -> str:
        question = messages[-1].content.strip() if messages else "your question"
        if mode == "beginner":
            answer = (
                f"You asked: “{question}”\n\n"
                "Think of a web application like a building: security checks are the locks "
                "and visitor rules. Start by identifying what you are protecting, then "
                "review one control at a time and verify it in an authorized environment. "
                "A real mentor would tailor the next steps to your system and evidence."
            )
        else:
            answer = (
                f"You asked: “{question}”\n\n"
                "A sound assessment starts with a defined authorization boundary, threat "
                "model, and reproducible evidence. Validate the relevant control in a "
                "representative environment, assess impact, and document mitigations. "
                "Map to CWE or OWASP only when the evidence supports that classification."
            )
        return f"[SIMULATED MOCK RESPONSE — no real AI model was used]\n\n{answer}"

    async def _chunks(self, text: str) -> AsyncIterator[str]:
        yield text

    def stream(
        self, *, system_prompt: str, messages: list[ConversationMessage], mode: str
    ) -> AsyncIterator[str]:
        return self._chunks("[SIMULATED MOCK RESPONSE] " + (messages[-1].content if messages else ""))
