from typing import Any

from groq import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    Groq,
    InternalServerError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
)

from app.services.ai.base import (
    AINonRetryableError,
    AIResponse,
    AIRetryableError,
    BaseAIProvider,
)


class GroqProvider(BaseAIProvider):
    """Groq free-tier adapter using the official groq Python SDK."""

    name = "groq"

    def __init__(self, api_key: str, model: str, timeout: int = 60, client: Any = None):
        self.api_key = (api_key or "").strip()
        self.model = model
        self.timeout = timeout
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.api_key:
            raise AINonRetryableError(
                "GROQ_API_KEY is not configured.",
                provider=self.name,
                code="missing_credentials",
            )
        self._client = Groq(api_key=self.api_key, timeout=float(self.timeout), max_retries=0)
        return self._client

    def _classify_exception(self, exc: Exception) -> Exception:
        if isinstance(exc, (AINonRetryableError, AIRetryableError)):
            return exc

        status_code = getattr(exc, "status_code", None)
        lower = str(exc).lower()

        if isinstance(exc, (AuthenticationError, PermissionDeniedError)) or status_code in (401, 403):
            return AINonRetryableError(
                "Groq API credentials are invalid or unauthorized.",
                provider=self.name,
                code="invalid_credentials",
                status_code=status_code or 401,
            )

        if isinstance(exc, NotFoundError) or status_code == 404:
            return AINonRetryableError(
                f"Groq model '{self.model}' was not found or is not available for this account.",
                provider=self.name,
                code="model_not_found",
                status_code=404,
            )

        if isinstance(exc, BadRequestError) or status_code == 400:
            if "safety" in lower or "policy" in lower:
                return AINonRetryableError(
                    "Groq refused the request due to safety filters.",
                    provider=self.name,
                    code="safety_refusal",
                    status_code=400,
                )
            return AINonRetryableError(
                "Groq rejected the request as malformed.",
                provider=self.name,
                code="bad_request",
                status_code=400,
            )

        if isinstance(exc, RateLimitError) or status_code == 429 or "rate limit" in lower:
            return AIRetryableError(
                "Groq free-tier rate limit reached (HTTP 429).",
                provider=self.name,
                code="rate_limit",
                status_code=429,
            )

        if isinstance(exc, (APITimeoutError, TimeoutError)) or "timeout" in lower:
            return AIRetryableError(
                "Groq request timed out.",
                provider=self.name,
                code="timeout",
                status_code=408,
            )

        if isinstance(exc, (InternalServerError, APIConnectionError)) or (isinstance(status_code, int) and status_code >= 500):
            return AIRetryableError(
                f"Groq temporary service error (HTTP {status_code or 503}).",
                provider=self.name,
                code="server_error",
                status_code=status_code or 503,
            )

        return AIRetryableError(
            f"Groq temporary error: {type(exc).__name__}",
            provider=self.name,
            code="connection_error",
            status_code=status_code if isinstance(status_code, int) else None,
        )

    def _extract_usage(self, resp: Any) -> dict[str, int]:
        usage = getattr(resp, "usage", None)
        if not usage:
            return {}
        return {
            "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
            "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
            "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
        }

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None = None,
    ) -> AIResponse:
        return self.chat(
            messages=[{"role": "user", "content": user_prompt}],
            system_prompt=system_prompt,
            json_mode=True,
        )

    def generate_text(self, system_prompt: str, user_prompt: str) -> AIResponse:
        return self.chat(
            messages=[{"role": "user", "content": user_prompt}],
            system_prompt=system_prompt,
            json_mode=False,
        )

    def chat(
        self,
        messages: list[dict[str, str]],
        system_prompt: str | None = None,
        json_mode: bool = False,
    ) -> AIResponse:
        client = self._get_client()
        full_messages: list[dict[str, str]] = []
        if system_prompt:
            full_messages.append({"role": "system", "content": system_prompt})
        full_messages.extend(messages)

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": full_messages,
            "temperature": 0.15,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        try:
            resp = client.chat.completions.create(**kwargs)
        except BadRequestError as exc:
            if json_mode and "json_validate_failed" in str(exc).lower():
                kwargs.pop("response_format", None)
                try:
                    resp = client.chat.completions.create(**kwargs)
                except Exception as retry_exc:
                    raise self._classify_exception(retry_exc) from retry_exc
            else:
                raise self._classify_exception(exc) from exc
        except Exception as exc:
            raise self._classify_exception(exc) from exc

        content = (resp.choices[0].message.content or "").strip() if resp.choices else ""
        if not content:
            raise AIRetryableError("Groq returned an empty response.", provider=self.name, code="empty_response")
        return AIResponse(
            content=content,
            provider=self.name,
            model=self.model,
            usage=self._extract_usage(resp),
        )

    def health_check(self) -> dict[str, Any]:
        configured = bool(self.api_key)
        return {
            "provider": self.name,
            "configured": configured,
            "model": self.model,
            "status": "ready" if configured else "missing_api_key",
            "error": None if configured else "GROQ_API_KEY is not set in backend environment.",
        }
