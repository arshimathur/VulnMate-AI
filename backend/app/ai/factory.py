from functools import lru_cache

from app.ai.base import AIProvider
from app.ai.mock_provider import MockProvider


@lru_cache
def get_ai_provider() -> AIProvider:
    """Return the configured provider. Milestone 2A intentionally uses mock only."""
    return MockProvider()
