from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "VulnMate AI API"
    api_prefix: str = "/api"
    cors_origins: str = "http://localhost:5173"
    database_url: str = "sqlite:///./vulnmate.db"
    ai_provider: Literal["mock", "gemini", "groq"] = "mock"
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    gemini_model: str = Field(default="gemini-3.8-flash", pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
    groq_model: str = Field(default="qwen/qwen3.8-27b", pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
    ai_timeout_seconds: float = Field(default=45.0, gt=0, le=180)
    ai_max_retries: int = Field(default=1, ge=0, le=1)
    ai_max_history_messages: int = Field(default=24, ge=0, le=100)
    ai_max_output_tokens: int = Field(default=1600, ge=64, le=8192)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def provider_key(self, provider: Literal["gemini", "groq"]) -> str | None:
        value = self.gemini_api_key if provider == "gemini" else self.groq_api_key
        if value is None:
            return None
        secret = value.get_secret_value().strip()
        return secret or None


@lru_cache
def get_settings() -> Settings:
    return Settings()
