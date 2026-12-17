from collections.abc import Callable
from dataclasses import dataclass
import logging
import time
from typing import Any

from app.config import settings
from app.services.ai.base import (
    AINonRetryableError,
    AIResponse,
    AIRetryableError,
    AIUnavailableError,
    BaseAIProvider,
)
from app.services.ai.gemini_provider import GeminiProvider
from app.services.ai.groq_provider import GroqProvider

logger = logging.getLogger(__name__)


@dataclass
class _CircuitState:
    consecutive_failures: int = 0
    opened_until: float = 0.0


class AIProviderManager:
    """Orchestrates primary/fallback free-tier AI providers with retries, backoff, circuit breaker, and consent checks."""

    def __init__(
        self,
        providers: dict[str, BaseAIProvider] | None = None,
        primary_provider: str | None = None,
        fallback_provider: str | None = None,
        provider_mode: str | None = None,
        enable_fallback: bool | None = None,
        max_retries: int | None = None,
        circuit_threshold: int | None = None,
        circuit_reset_seconds: int | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ):
        self._providers = providers
        self._primary_override = primary_provider
        self._fallback_override = fallback_provider
        self._mode_override = provider_mode
        self._enable_fallback_override = enable_fallback
        self._max_retries_override = max_retries
        self._circuit_threshold_override = circuit_threshold
        self._circuit_reset_override = circuit_reset_seconds
        self._sleep = sleep_fn
        self._circuits: dict[str, _CircuitState] = {}

    def _get_providers(self) -> dict[str, BaseAIProvider]:
        if self._providers is not None:
            return self._providers
        return {
            "gemini": GeminiProvider(
                api_key=settings.GEMINI_API_KEY,
                model=settings.GEMINI_MODEL,
                timeout=settings.AI_REQUEST_TIMEOUT,
            ),
            "groq": GroqProvider(
                api_key=settings.GROQ_API_KEY,
                model=settings.GROQ_MODEL,
                timeout=settings.AI_REQUEST_TIMEOUT,
            ),
        }

    @property
    def primary_name(self) -> str:
        return self._primary_override or settings.AI_PRIMARY_PROVIDER

    @property
    def fallback_name(self) -> str:
        if self._fallback_override is not None:
            return self._fallback_override
        return settings.AI_FALLBACK_PROVIDER

    @property
    def fallback_enabled(self) -> bool:
        mode = self._mode_override or settings.AI_PROVIDER_MODE
        flag = settings.AI_ENABLE_FALLBACK if self._enable_fallback_override is None else self._enable_fallback_override
        return mode == "fallback" and flag

    @property
    def max_retries(self) -> int:
        return settings.AI_MAX_RETRIES if self._max_retries_override is None else self._max_retries_override

    @property
    def circuit_threshold(self) -> int:
        return settings.AI_CIRCUIT_BREAKER_THRESHOLD if self._circuit_threshold_override is None else self._circuit_threshold_override

    @property
    def circuit_reset_seconds(self) -> int:
        return settings.AI_CIRCUIT_BREAKER_RESET_SECONDS if self._circuit_reset_override is None else self._circuit_reset_override

    def _is_circuit_open(self, provider_name: str) -> bool:
        state = self._circuits.get(provider_name)
        if not state or state.opened_until <= 0:
            return False
        if time.monotonic() >= state.opened_until:
            state.consecutive_failures = 0
            state.opened_until = 0.0
            return False
        return True

    def _record_success(self, provider_name: str) -> None:
        self._circuits[provider_name] = _CircuitState(consecutive_failures=0, opened_until=0.0)

    def _record_failure(self, provider_name: str) -> None:
        state = self._circuits.setdefault(provider_name, _CircuitState())
        state.consecutive_failures += 1
        if state.consecutive_failures >= self.circuit_threshold:
            state.opened_until = time.monotonic() + self.circuit_reset_seconds
            logger.warning("Circuit breaker opened for AI provider '%s' for %ss.", provider_name, self.circuit_reset_seconds)

    def _build_provider_sequence(self, allowed_providers: set[str] | None) -> list[str]:
        candidates = [self.primary_name]
        if self.fallback_enabled and self.fallback_name and self.fallback_name != self.primary_name:
            candidates.append(self.fallback_name)

        if allowed_providers is not None:
            candidates = [p for p in candidates if p in allowed_providers]
        return candidates

    def _execute_with_retry(
        self,
        provider_name: str,
        provider: BaseAIProvider,
        fn: Callable[[BaseAIProvider], AIResponse],
    ) -> AIResponse:
        attempts = self.max_retries + 1
        last_exc: Exception | None = None
        for attempt in range(attempts):
            try:
                res = fn(provider)
                self._record_success(provider_name)
                return res
            except AINonRetryableError:
                raise
            except AIRetryableError as exc:
                last_exc = exc
                self._record_failure(provider_name)
                if attempt < attempts - 1:
                    delay = min(4.0, 0.5 * (2 ** attempt))
                    self._sleep(delay)
        assert last_exc is not None
        raise last_exc

    def _run(
        self,
        fn: Callable[[BaseAIProvider], AIResponse],
        allowed_providers: set[str] | None = None,
    ) -> AIResponse:
        providers = self._get_providers()
        sequence = self._build_provider_sequence(allowed_providers)

        if not sequence:
            raise AIUnavailableError(
                "No AI provider is permitted under your current privacy consent settings.",
                code="consent_blocked",
            )

        errors: list[str] = []
        for idx, name in enumerate(sequence):
            provider = providers.get(name)
            if not provider:
                errors.append(f"{name}: provider not registered")
                continue

            if not provider.health_check().get("configured", False):
                errors.append(f"{name}: API key not configured")
                continue

            if self._is_circuit_open(name):
                errors.append(f"{name}: circuit breaker temporarily open after repeated failures")
                continue

            try:
                return self._execute_with_retry(name, provider, fn)
            except AINonRetryableError as exc:
                # Never fallback on invalid credentials, safety refusals, or malformed user requests
                raise exc
            except AIRetryableError as exc:
                errors.append(f"{name}: {exc}")
                if idx == 0 and len(sequence) > 1:
                    logger.warning("Primary AI provider '%s' failed (%s); falling back to '%s'.", name, exc, sequence[1])

        raise AIUnavailableError(
            "All configured AI providers are currently unavailable (" + "; ".join(errors) + "). "
            "Verify your GEMINI_API_KEY / GROQ_API_KEY in backend/.env or retry shortly.",
            code="all_providers_unavailable",
        )

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None = None,
        allowed_providers: set[str] | None = None,
    ) -> AIResponse:
        return self._run(
            lambda p: p.generate_structured(system_prompt, user_prompt, response_schema),
            allowed_providers=allowed_providers,
        )

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        allowed_providers: set[str] | None = None,
    ) -> AIResponse:
        return self._run(
            lambda p: p.generate_text(system_prompt, user_prompt),
            allowed_providers=allowed_providers,
        )

    def chat(
        self,
        messages: list[dict[str, str]],
        system_prompt: str | None = None,
        json_mode: bool = False,
        allowed_providers: set[str] | None = None,
    ) -> AIResponse:
        return self._run(
            lambda p: p.chat(messages, system_prompt=system_prompt, json_mode=json_mode),
            allowed_providers=allowed_providers,
        )

    def health_check(self) -> dict[str, Any]:
        providers = self._get_providers()
        details = {}
        any_ready = False
        for name, prov in providers.items():
            h = prov.health_check()
            circuit_open = self._is_circuit_open(name)
            h["circuit_open"] = circuit_open
            if h.get("configured") and not circuit_open:
                any_ready = True
            details[name] = h

        return {
            "available": any_ready,
            "mode": self._mode_override or settings.AI_PROVIDER_MODE,
            "primary_provider": self.primary_name,
            "fallback_provider": self.fallback_name if self.fallback_enabled else None,
            "fallback_enabled": self.fallback_enabled,
            "providers": details,
            "error": None if any_ready else "No free-tier AI provider API key is configured (set GEMINI_API_KEY or GROQ_API_KEY in backend/.env).",
        }


ai_manager = AIProviderManager()
