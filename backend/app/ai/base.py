import asyncio
import math
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Literal, TypeVar

Role = Literal["user", "assistant"]
T = TypeVar("T")


@dataclass(frozen=True)
class ConversationMessage:
    role: Role
    content: str


@dataclass(frozen=True)
class ModelMetadata:
    provider: str
    model: str
    simulated: bool


class ProviderError(Exception):
    status_code = 502
    retry_after: int | None = None
    error_code = "provider_error"

    def __init__(self, public_message: str, *, retry_after: int | None = None):
        super().__init__(public_message)
        self.public_message = public_message
        self.retry_after = retry_after


class ProviderConfigurationError(ProviderError):
    status_code = 503
    error_code = "provider_not_configured"


class ProviderAuthenticationError(ProviderConfigurationError):
    error_code = "provider_authentication_failed"


class ProviderRateLimitError(ProviderError):
    status_code = 429
    error_code = "provider_rate_limited"

    def __init__(self, public_message: str, *, retry_after: int | None = None, dimension: str = "unknown"):
        super().__init__(public_message, retry_after=retry_after)
        self.limit_dimension = dimension
        if dimension in {"rpm", "tpm", "otpm"}:
            self.error_code = f"provider_rate_limited_{dimension}"


class ProviderQuotaExceededError(ProviderError):
    status_code = 429
    error_code = "provider_quota_exceeded"

    def __init__(self, public_message: str | None = None):
        super().__init__(public_message or
                         "The AI provider's available quota appears exhausted. Check provider usage or billing before retrying.")


class ProviderUnavailableError(ProviderError):
    status_code = 503
    error_code = "provider_unavailable"


class ProviderDataPolicyError(ProviderError):
    status_code = 422
    error_code = "external_data_confirmation_required"


class ProviderResponseError(ProviderError):
    status_code = 502
    error_code = "provider_invalid_response"


async def call_with_retry(
    call: Callable[[], Awaitable[T]], *, timeout_seconds: float, max_retries: int,
    on_attempt: Callable[[int], None] | None = None,
    on_error: Callable[[Exception, int], None] | None = None,
) -> T:
    """Bound a provider call and retry only a short, explicitly retryable 429."""
    attempts = 0
    while True:
        if on_attempt is not None:
            on_attempt(attempts)
        try:
            async with asyncio.timeout(timeout_seconds):
                return await call()
        except ProviderRateLimitError as exc:
            if on_error is not None:
                on_error(exc, attempts)
            retry_after = exc.retry_after
            if attempts >= max_retries or retry_after is None or not 0 < retry_after <= 2:
                raise
            attempts += 1
            await asyncio.sleep(retry_after)
        except TimeoutError as exc:
            normalized = ProviderUnavailableError("The AI provider timed out. Please try again.")
            if on_error is not None:
                on_error(normalized, attempts)
            raise normalized from exc
        except Exception as exc:
            if on_error is not None:
                on_error(exc, attempts)
            raise


def normalize_provider_exception(provider: str, exc: Exception) -> ProviderError:
    """Translate SDK exceptions to safe, stable application errors."""
    if isinstance(exc, ProviderError):
        return exc
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if isinstance(status, int):
        if status in (401, 403):
            return ProviderAuthenticationError(
                f"{provider.title()} rejected its configured credentials. Verify the backend API key."
            )
        if status == 429:
            headers = getattr(getattr(exc, "response", None), "headers", {}) or {}
            retry_after = _parse_retry_after(headers.get("retry-after"))
            return ProviderRateLimitError(
                "The AI provider is temporarily rate limited. Please try again shortly.", retry_after=retry_after
            )
        if status in (408, 425, 498) or status >= 500:
            return ProviderUnavailableError("The AI provider is temporarily unavailable. Please try again.")
        return ProviderResponseError("The AI provider rejected the request or returned an invalid response.")

    exception_names = {base.__name__.lower() for base in type(exc).__mro__}
    if any(any(marker in name for marker in ("timeout", "connection", "network")) for name in exception_names):
        return ProviderUnavailableError("Could not connect to the AI provider. Please try again.")
    return ProviderResponseError("The AI provider returned an unexpected response.")


def _parse_retry_after(value: object) -> int | None:
    """Parse Retry-After delta seconds or HTTP-date without exposing its value."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return max(0, math.ceil(float(value.strip())))
    except (ValueError, OverflowError):
        try:
            retry_at = parsedate_to_datetime(value)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            return max(0, math.ceil((retry_at - datetime.now(timezone.utc)).total_seconds()))
        except (TypeError, ValueError, OverflowError):
            return None


class AIProvider(ABC):
    @property
    @abstractmethod
    def metadata(self) -> ModelMetadata: ...

    @abstractmethod
    async def generate(
        self, *, system_prompt: str, messages: list[ConversationMessage], mode: str
    ) -> str: ...

    @abstractmethod
    def stream(
        self, *, system_prompt: str, messages: list[ConversationMessage], mode: str
    ) -> AsyncIterator[str]: ...

    async def aclose(self) -> None:
        """Release provider resources when the application shuts down."""
