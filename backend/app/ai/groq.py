import asyncio
import logging
from collections.abc import Mapping
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

from groq import AsyncGroq

from app.ai.base import (
    AIProvider,
    ConversationMessage,
    ModelMetadata,
    ProviderConfigurationError,
    ProviderError,
    ProviderQuotaExceededError,
    ProviderRateLimitError,
    _parse_retry_after,
    call_with_retry,
    normalize_provider_exception,
)

logger = logging.getLogger(__name__)
_MAX_GROQ_OUTPUT_TOKENS = 900

_QUOTA_ERROR_CODES = {
    "billing_hard_limit_reached", "credits_exhausted", "daily_limit_exceeded",
    "insufficient_quota", "quota_exceeded", "usage_limit_exceeded",
}
_SAFE_PROVIDER_ERROR_CODES = _QUOTA_ERROR_CODES | {
    "rate_limit_exceeded", "requests_per_minute", "tokens_per_minute",
    "output_tokens_per_minute", "requests_per_day", "tokens_per_day",
}
_LIMIT_MESSAGES = {
    "otpm": "The Groq output-token-per-minute limit was reached. Please wait before trying again.",
    "tpm": "The Groq token-per-minute limit was reached. Please wait before trying again.",
    "rpm": "The Groq request-per-minute limit was reached. Please wait before trying again.",
}


def _groq_error_object(exc: BaseException) -> Mapping[str, Any] | None:
    """Return decoded structured error fields only; never log the response body."""
    current: BaseException | None = exc
    visited: set[int] = set()
    while current is not None and id(current) not in visited:
        visited.add(id(current))
        body = getattr(current, "body", None)
        if isinstance(body, Mapping):
            error = body.get("error", body)
            if isinstance(error, Mapping):
                return error
        current = current.__cause__ or current.__context__
    return None


def _safe_provider_error_code(exc: BaseException) -> str:
    error = _groq_error_object(exc)
    code = error.get("code") if error else None
    if isinstance(code, str) and code.strip().lower() in _SAFE_PROVIDER_ERROR_CODES:
        return code.strip().lower()
    return "unknown"


def _groq_limit_dimension(exc: BaseException) -> str:
    """Classify only explicit provider limit labels; ambiguous 429s stay generic."""
    if _upstream_http_status(exc) == 402:
        return "quota"
    error = _groq_error_object(exc)
    if error is None:
        return "unknown"
    code = error.get("code")
    kind = error.get("type")
    message = error.get("message")
    code_text = code.strip().lower().replace("-", "_").replace(" ", "_") if isinstance(code, str) else ""
    kind_text = kind.strip().lower() if isinstance(kind, str) else ""
    safe_message = message.lower() if isinstance(message, str) else ""
    signal = " ".join((code_text, kind_text, safe_message))

    if code_text in {"daily_limit_exceeded", "requests_per_day", "tokens_per_day"} or any(marker in safe_message for marker in (
        "tokens per day", "requests per day", "tokens/day", "requests/day", "(tpd)", "(rpd)",
    )):
        return "daily_quota"
    if code_text in _QUOTA_ERROR_CODES or kind_text in _QUOTA_ERROR_CODES or any(marker in safe_message for marker in (
        "insufficient quota", "quota exhausted", "quota exceeded", "billing limit", "credits exhausted",
    )):
        return "quota"
    if code_text == "output_tokens_per_minute" or "output tokens per minute" in signal or "otpm" in signal:
        return "otpm"
    if code_text == "tokens_per_minute" or "tokens per minute" in signal or "tpm" in signal:
        return "tpm"
    if code_text == "requests_per_minute" or "requests per minute" in signal or "rpm" in signal:
        return "rpm"
    return "unknown"


def _normalize_groq_exception(exc: Exception) -> ProviderError:
    if isinstance(exc, ProviderError):
        return exc
    dimension = _groq_limit_dimension(exc)
    if dimension == "daily_quota":
        return ProviderQuotaExceededError(
            "The Groq daily usage limit was reached. Please check your provider usage and try again after it resets."
        )
    if dimension == "quota":
        return ProviderQuotaExceededError()
    if dimension in _LIMIT_MESSAGES:
        headers = getattr(getattr(exc, "response", None), "headers", {}) or {}
        retry_after = _parse_retry_after(headers.get("retry-after"))
        if dimension == "otpm":
            retry_after = max(60, retry_after or 0)
        return ProviderRateLimitError(
            _LIMIT_MESSAGES[dimension],
            retry_after=retry_after,
            dimension=dimension,
        )
    return normalize_provider_exception("Groq", exc)


def _upstream_http_status(exc: BaseException) -> int | None:
    """Find only a numeric upstream HTTP status in the SDK exception chain."""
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
        # The configured shared ceiling may be higher for other providers;
        # keep Groq requests below its confirmed 1,000 OTPM allowance.
        self._max_output_tokens = min(max_output_tokens, _MAX_GROQ_OUTPUT_TOKENS)
        self._client = client or AsyncGroq(api_key=api_key, timeout=timeout_seconds, max_retries=0)

    @property
    def metadata(self) -> ModelMetadata:
        return ModelMetadata(provider="groq", model=self._model, simulated=False)

    def _log_attempt(self, retry_count: int, request_id: str) -> None:
        logger.info(
            "AI provider request started provider=%s model_id=%s max_tokens=%s retry_count=%s request_id=%s",
            "groq", self._model, self._max_output_tokens, retry_count, request_id,
            extra={
                "provider_name": "groq",
                "provider_model_id": self._model,
                "max_tokens": self._max_output_tokens,
                "retry_count": retry_count,
                "request_id": request_id,
            },
        )

    def _log_failure(self, exc: Exception, request_id: str, retry_count: int) -> ProviderError:
        normalized = _normalize_groq_exception(exc)
        upstream_status = _upstream_http_status(exc)
        category = normalized.error_code
        provider_error_code = _safe_provider_error_code(exc)
        logger.warning(
            "AI provider request failed provider=%s model_id=%s provider_error_code=%s upstream_http_status=%s "
            "normalized_error_category=%s max_tokens=%s retry_count=%s request_id=%s",
            "groq", self._model, provider_error_code, upstream_status, category, self._max_output_tokens, retry_count, request_id,
            extra={
                "provider_name": "groq",
                "provider_model_id": self._model,
                "provider_error_code": provider_error_code,
                "upstream_http_status": upstream_status,
                "normalized_error_category": category,
                "max_tokens": self._max_output_tokens,
                "retry_count": retry_count,
                "request_id": request_id,
            },
        )
        return normalized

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
            raise _normalize_groq_exception(exc) from exc
        try:
            answer = response.choices[0].message.content
        except (AttributeError, IndexError, TypeError) as exc:
            raise ProviderError("The AI provider returned an invalid response.") from exc
        if not isinstance(answer, str) or not answer.strip():
            raise ProviderError("The AI provider returned an empty response.")
        return answer.strip()

    async def generate(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> str:
        request_id = str(uuid4())

        def log_attempt(current_retry_count: int) -> None:
            self._log_attempt(current_retry_count, request_id)

        def log_error(exc: Exception, current_retry_count: int) -> None:
            self._log_failure(exc, request_id, current_retry_count)

        try:
            return await call_with_retry(
                lambda: self._generate_once(system_prompt=system_prompt, messages=messages),
                timeout_seconds=self._timeout, max_retries=self._max_retries,
                on_attempt=log_attempt,
                on_error=log_error,
            )
        except Exception as exc:
            normalized = _normalize_groq_exception(exc)
            if normalized is exc:
                raise
            raise normalized from exc

    async def _stream_response(self, *, system_prompt: str, messages: list[ConversationMessage]) -> AsyncIterator[str]:
        request_id = str(uuid4())
        self._log_attempt(0, request_id)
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
            normalized = self._log_failure(exc, request_id, 0)
            if normalized is exc:
                raise
            raise normalized from exc

    def stream(self, *, system_prompt: str, messages: list[ConversationMessage], mode: str) -> AsyncIterator[str]:
        return self._stream_response(system_prompt=system_prompt, messages=messages)

    async def aclose(self) -> None:
        close = getattr(self._client, "close", None)
        if close is not None:
            await close()
