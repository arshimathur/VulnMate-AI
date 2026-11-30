import asyncio
from collections.abc import AsyncIterator
from typing import Any

from groq import AsyncGroq

from app.ai.base import (
    AIProvider,
    ConversationMessage,
    ModelMetadata,
    ProviderConfigurationError,
    ProviderError,
    call_with_retry,
    normalize_provider_exception,
)


class GroqProvider(AIProvider):
    def __init__(
        self, *, api_key: str, model: str, timeout_seconds: float = 45.0,
        max_retries: int = 1, max_output_tokens: int = 1600, client: Any | None = None,
    ) -> None:
        if not api_key.strip():
            raise ProviderConfigurationError("Groq is selected but GROQ_API_KEY is not configured in the backend environment.")
        self._model = model
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._max_output_tokens = max_output_tokens
        self._client = client or AsyncGroq(api_key=api_key, timeout=timeout_seconds, max_retries=0)

    @property
    def metadata(self) -> ModelMetadata:
        return ModelMetadata(provider="groq", model=self._model, simulated=False)

    @staticmethod
    def _messages(system_prompt: str, messages: list[ConversationMessage]) -> list[dict[str, str]]:
        return [{"role": "system", "content": system_prompt}] + [
            {"role": message.role, "content": message.content} for message in messages
        ]

    async def _generate_once(self, *, system_prompt: str, messages: list[ConversationMessage]) -> str:
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=self._messages(system_prompt, messages),
                max_tokens=self._max_output_tokens,
                temperature=0.2,
            )
        except Exception as exc:
            raise normalize_provider_exception("Groq", exc) from exc
        try:
            answer = response.choices[0].message.content
        except (AttributeError, IndexError, TypeError) as exc:
            raise ProviderError("The AI provider returned an invalid response.") from exc
        if not isinstance(answer, str) or not answer.strip():
            raise ProviderError("The AI provider returned an empty response.")
        return answer.strip()

    async def generate(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> str:
        try:
            return await call_with_retry(
                lambda: self._generate_once(system_prompt=system_prompt, messages=messages),
                timeout_seconds=self._timeout, max_retries=self._max_retries,
            )
        except Exception as exc:
            raise normalize_provider_exception("Groq", exc) from exc

    async def _stream_response(self, *, system_prompt: str, messages: list[ConversationMessage]) -> AsyncIterator[str]:
        try:
            async with asyncio.timeout(self._timeout):
                stream = await self._client.chat.completions.create(
                    model=self._model,
                    messages=self._messages(system_prompt, messages),
                    max_tokens=self._max_output_tokens,
                    temperature=0.2,
                    stream=True,
                )
                async for chunk in stream:
                    try:
                        text = chunk.choices[0].delta.content
                    except (AttributeError, IndexError, TypeError):
                        continue
                    if text:
                        yield text
        except Exception as exc:
            raise normalize_provider_exception("Groq", exc) from exc

    def stream(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> AsyncIterator[str]:
        return self._stream_response(system_prompt=system_prompt, messages=messages)

    async def aclose(self) -> None:
        close = getattr(self._client, "close", None)
        if close is not None:
            await close()
