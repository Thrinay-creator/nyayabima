from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class AIProviderError(Exception):
    """Base error for normalized AI provider failures."""

    def __init__(self, message: str, provider: str = "unknown", code: str = "provider_error", status_code: int | None = None):
        super().__init__(message)
        self.provider = provider
        self.code = code
        self.status_code = status_code


class AIRetryableError(AIProviderError):
    """Transient failure (HTTP 429, 5xx, timeout, network error) eligible for retry/fallback."""


class AINonRetryableError(AIProviderError):
    """Deterministic failure (invalid credentials, safety refusal, malformed request). Must NOT fallback."""


class AIUnavailableError(AIProviderError):
    """All configured/consented providers are unavailable or unconfigured."""


@dataclass
class AIResponse:
    content: str
    provider: str
    model: str
    usage: dict[str, int] = field(default_factory=dict)
    status: str = "ok"


class BaseAIProvider(ABC):
    """Provider-independent interface for structured, text, and chat generation."""

    name: str

    @abstractmethod
    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None = None,
    ) -> AIResponse:
        """Generate a JSON response conforming to an optional schema."""

    @abstractmethod
    def generate_text(self, system_prompt: str, user_prompt: str) -> AIResponse:
        """Generate plain text output."""

    @abstractmethod
    def chat(
        self,
        messages: list[dict[str, str]],
        system_prompt: str | None = None,
        json_mode: bool = False,
    ) -> AIResponse:
        """Multi-turn chat completion."""

    @abstractmethod
    def health_check(self) -> dict[str, Any]:
        """Return sanitized provider configuration and readiness status (no secrets)."""
