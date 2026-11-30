import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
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
    call: Callable[[], Awaitable[T]], *, timeout_seconds: float, max_retries: int
) -> T:
    """Bound a provider call and retry only a short, explicitly retryable 429."""
    attempts = 0
    while True:
        try:
            async with asyncio.timeout(timeout_seconds):
                return await call()
        except ProviderRateLimitError as exc:
            retry_after = exc.retry_after
            if attempts >= max_retries or retry_after is None or not 0 < retry_after <= 2:
                raise
            attempts += 1
            await asyncio.sleep(retry_after)
        except TimeoutError as exc:
            raise ProviderUnavailableError("The AI provider timed out. Please try again.") from exc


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
            try:
                retry_after = max(0, int(float(headers.get("retry-after", ""))))
            except (TypeError, ValueError):
                retry_after = None
            return ProviderRateLimitError(
                "The AI provider rate limit was reached. Please try again shortly.", retry_after=retry_after
            )
        if status in (408, 425, 498) or status >= 500:
            return ProviderUnavailableError("The AI provider is temporarily unavailable. Please try again.")
        return ProviderResponseError("The AI provider rejected the request or returned an invalid response.")

    exception_names = {base.__name__.lower() for base in type(exc).__mro__}
    if any(any(marker in name for marker in ("timeout", "connection", "network")) for name in exception_names):
        return ProviderUnavailableError("Could not connect to the AI provider. Please try again.")
    return ProviderResponseError("The AI provider returned an unexpected response.")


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
