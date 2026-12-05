from functools import lru_cache
from typing import Literal

from app.ai.base import (
    AIProvider,
    ModelMetadata,
    ProviderConfigurationError,
)
from app.ai.mock_provider import MockProvider
from app.core.config import Settings, get_settings

ProviderName = Literal["gemini", "groq"]


def _missing_key(provider: str) -> str:
    return "GEMINI_API_KEY" if provider == "gemini" else "GROQ_API_KEY"


@lru_cache(maxsize=1)
def get_ai_provider() -> AIProvider:
    """Create the configured provider. Mock remains the safe default."""
    settings = get_settings()
    if settings.ai_provider == "mock":
        return MockProvider()
    return create_ai_provider(settings.ai_provider, settings=settings)


def create_ai_provider(
    provider_name: ProviderName,
    *,
    settings: Settings | None = None,
    max_retries: int | None = None,
) -> AIProvider:
    """Construct an explicitly selected real provider without changing app selection."""
    settings = settings or get_settings()
    api_key = settings.provider_key(provider_name)
    if not api_key:
        raise ProviderConfigurationError(
            f"{provider_name.title()} is selected but {_missing_key(provider_name)} is not configured in the backend environment."
        )
    shared = {
        "timeout_seconds": settings.ai_timeout_seconds,
        "max_retries": settings.ai_max_retries if max_retries is None else max_retries,
        "max_output_tokens": settings.ai_max_output_tokens,
    }
    if provider_name == "gemini":
        from app.ai.gemini import GeminiProvider
        return GeminiProvider(api_key=api_key, model=settings.gemini_model, **shared)
    from app.ai.groq import GroqProvider
    return GroqProvider(api_key=api_key, model=settings.groq_model, **shared)


def provider_status(settings: Settings | None = None) -> tuple[ModelMetadata, bool]:
    settings = settings or get_settings()
    if settings.ai_provider == "mock":
        return MockProvider().metadata, True
    model = settings.gemini_model if settings.ai_provider == "gemini" else settings.groq_model
    metadata = ModelMetadata(provider=settings.ai_provider, model=model, simulated=False)
    return metadata, bool(settings.provider_key(settings.ai_provider))


async def close_ai_provider() -> None:
    if get_ai_provider.cache_info().currsize:
        provider = get_ai_provider()
        await provider.aclose()
    get_ai_provider.cache_clear()
