from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: Literal["development", "production"] = "development"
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
    auth_secret_key: SecretStr | None = None
    auth_session_ttl_seconds: int = Field(default=43_200, ge=300, le=2_592_000)
    auth_cookie_name: str = Field(
        default="vulnmate_session", min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"
    )
    auth_cookie_secure: bool = False
    auth_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    auth_login_max_failures: int = Field(default=5, ge=3, le=20)
    auth_login_window_seconds: int = Field(default=900, ge=60, le=86_400)
    auth_login_cooldown_seconds: int = Field(default=300, ge=30, le=3_600)
    auth_login_account_max_failures: int = Field(default=15, ge=3, le=100)
    auth_login_account_cooldown_seconds: int = Field(default=120, ge=30, le=3_600)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    @model_validator(mode="after")
    def validate_auth_production_settings(self) -> "Settings":
        if self.app_env == "production":
            secret = self.auth_secret_key.get_secret_value().strip() if self.auth_secret_key else ""
            if len(secret) < 32:
                raise ValueError("AUTH_SECRET_KEY must be configured with at least 32 characters in production.")
            if not self.auth_cookie_secure:
                raise ValueError("AUTH_COOKIE_SECURE must be true in production.")
            origins = self.cors_origin_list
            if not origins or "*" in origins:
                raise ValueError("Production CORS origins must be explicit HTTPS origins.")
            for origin in origins:
                parsed = urlsplit(origin)
                if parsed.scheme != "https" or not parsed.netloc or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
                    raise ValueError("Production CORS origins must be explicit HTTPS origins without paths or credentials.")
                try:
                    parsed.port
                except ValueError as exc:
                    raise ValueError("Production CORS origins must use a valid port.") from exc
                if not parsed.hostname or any(char.isspace() for char in parsed.netloc):
                    raise ValueError("Production CORS origins must contain a valid host.")
                if parsed.hostname.lower() in {"localhost", "127.0.0.1", "::1"}:
                    raise ValueError("Production CORS origins cannot use localhost.")
        if self.auth_cookie_samesite == "none" and not self.auth_cookie_secure:
            raise ValueError("AUTH_COOKIE_SECURE must be true when AUTH_COOKIE_SAMESITE is none.")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def provider_key(self, provider: Literal["gemini", "groq"]) -> str | None:
        value = self.gemini_api_key if provider == "gemini" else self.groq_api_key
        if value is None:
            return None
        secret = value.get_secret_value().strip()
        return secret or None

    @property
    def auth_secret(self) -> str | None:
        if self.auth_secret_key is None:
            return None
        secret = self.auth_secret_key.get_secret_value().strip()
        return secret or None


@lru_cache
def get_settings() -> Settings:
    return Settings()
