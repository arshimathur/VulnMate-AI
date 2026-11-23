from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal

Role = Literal["user", "assistant"]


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
    """Normalized error raised when a provider cannot generate a response."""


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
