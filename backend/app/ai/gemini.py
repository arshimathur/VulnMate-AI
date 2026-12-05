import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

from google import genai
from google.genai import types

from app.ai.base import (
    AIProvider,
    ConversationMessage,
    ModelMetadata,
    ProviderConfigurationError,
    ProviderError,
    ProviderRateLimitError,
    call_with_retry,
    normalize_provider_exception,
)

logger = logging.getLogger(__name__)


def _upstream_http_status(exc: BaseException) -> int | None:
    """Find only a numeric HTTP status in an SDK exception/cause chain."""
    current: BaseException | None = exc
    visited: set[int] = set()
    while current is not None and id(current) not in visited:
        visited.add(id(current))
        response = getattr(current, "response", None)
        values = () if isinstance(current, ProviderError) else (
            getattr(current, "status_code", None),
            getattr(current, "code", None),
            getattr(response, "status_code", None),
            getattr(response, "status", None),
        )
        for value in values:
            if isinstance(value, int) and not isinstance(value, bool) and 100 <= value <= 599:
                return value
            if isinstance(value, str) and value.isdecimal() and 100 <= int(value) <= 599:
                return int(value)
        current = current.__cause__ or current.__context__
    return None


class GeminiProvider(AIProvider):
    def __init__(
        self, *, api_key: str, model: str, timeout_seconds: float = 45.0,
        max_retries: int = 1, max_output_tokens: int = 1600, client: Any | None = None,
    ) -> None:
        if not api_key.strip():
            raise ProviderConfigurationError("Gemini is selected but GEMINI_API_KEY is not configured in the backend environment.")
        self._model = model
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._max_output_tokens = max_output_tokens
        self._client = client or genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=int(timeout_seconds * 1000),
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    @property
    def metadata(self) -> ModelMetadata:
        return ModelMetadata(provider="gemini", model=self._model, simulated=False)

    def _log_failure(self, exc: Exception, request_id: str) -> ProviderError:
        normalized = normalize_provider_exception("Gemini", exc)
        upstream_status = _upstream_http_status(exc)
        category = normalized.error_code
        logger.warning(
            "AI provider request failed provider=%s model_id=%s upstream_http_status=%s "
            "normalized_error_category=%s request_id=%s",
            "gemini", self._model, upstream_status, category, request_id,
            extra={
                "provider_name": "gemini",
                "provider_model_id": self._model,
                "upstream_http_status": upstream_status,
                "normalized_error_category": category,
                "request_id": request_id,
            },
        )
        return normalized

    @staticmethod
    def _contents(messages: list[ConversationMessage]) -> list[dict[str, Any]]:
        return [
            {"role": "model" if message.role == "assistant" else "user", "parts": [{"text": message.content}]}
            for message in messages
        ]

    async def _generate_once(self, *, system_prompt: str, messages: list[ConversationMessage]) -> str:
        try:
            response = await self._client.aio.models.generate_content(
                model=self._model,
                contents=self._contents(messages),
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    max_output_tokens=self._max_output_tokens,
                    temperature=0.2,
                ),
            )
        except Exception as exc:
            raise normalize_provider_exception("Gemini", exc) from exc
        answer = getattr(response, "text", None)
        if not isinstance(answer, str) or not answer.strip():
            raise ProviderError("The AI provider returned an empty response.")
        return answer.strip()

    async def generate(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> str:
        request_id = str(uuid4())
        try:
            return await call_with_retry(
                lambda: self._generate_once(system_prompt=system_prompt, messages=messages),
                timeout_seconds=self._timeout, max_retries=self._max_retries,
            )
        except Exception as exc:
            normalized = self._log_failure(exc, request_id)
            if normalized is exc:
                raise
            raise normalized from exc

    async def _stream_response(self, *, system_prompt: str, messages: list[ConversationMessage]) -> AsyncIterator[str]:
        request_id = str(uuid4())
        try:
            async with asyncio.timeout(self._timeout):
                stream = await self._client.aio.models.generate_content_stream(
                    model=self._model,
                    contents=self._contents(messages),
                    config=types.GenerateContentConfig(system_instruction=system_prompt, max_output_tokens=self._max_output_tokens),
                )
                async for chunk in stream:
                    text = getattr(chunk, "text", None)
                    if text:
                        yield text
        except Exception as exc:
            normalized = self._log_failure(exc, request_id)
            if normalized is exc:
                raise
            raise normalized from exc

    def stream(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> AsyncIterator[str]:
        return self._stream_response(system_prompt=system_prompt, messages=messages)

    async def aclose(self) -> None:
        aio = getattr(self._client, "aio", None)
        close = getattr(aio, "aclose", None)
        if close is not None:
            await close()
