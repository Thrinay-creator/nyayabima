from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.services.ai.base import (
    AINonRetryableError,
    AIResponse,
    AIRetryableError,
    BaseAIProvider,
)


class GeminiProvider(BaseAIProvider):
    """Google Gemini free-tier adapter using the official google-genai Python SDK."""

    name = "gemini"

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
                "GEMINI_API_KEY is not configured.",
                provider=self.name,
                code="missing_credentials",
            )
        self._client = genai.Client(
            api_key=self.api_key,
            http_options=types.HttpOptions(timeout=self.timeout * 1000),
        )
        return self._client

    def _classify_exception(self, exc: Exception) -> Exception:
        if isinstance(exc, (AINonRetryableError, AIRetryableError)):
            return exc

        msg = str(exc)
        lower = msg.lower()
        status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)

        if isinstance(exc, TimeoutError) or "timeout" in lower or "timed out" in lower:
            return AIRetryableError(
                "Gemini request timed out.",
                provider=self.name,
                code="timeout",
                status_code=408,
            )

        if status_code in (401, 403) or "api key not valid" in lower or "invalid api key" in lower or "permission_denied" in lower:
            return AINonRetryableError(
                "Gemini API credentials are invalid or unauthorized.",
                provider=self.name,
                code="invalid_credentials",
                status_code=status_code or 401,
            )

        if "safety" in lower or "blocked" in lower or "recitation" in lower:
            return AINonRetryableError(
                "Gemini refused the request due to safety filters.",
                provider=self.name,
                code="safety_refusal",
                status_code=status_code,
            )

        if status_code == 400 or "invalid_argument" in lower:
            return AINonRetryableError(
                "Gemini rejected the request as malformed.",
                provider=self.name,
                code="bad_request",
                status_code=400,
            )

        if status_code == 429 or "429" in lower or "resource_exhausted" in lower or "rate limit" in lower or "quota" in lower:
            return AIRetryableError(
                "Gemini free-tier rate limit or quota reached (HTTP 429).",
                provider=self.name,
                code="rate_limit",
                status_code=429,
            )

        if (isinstance(status_code, int) and status_code >= 500) or isinstance(exc, genai_errors.ServerError):
            return AIRetryableError(
                f"Gemini service error (HTTP {status_code or 500}).",
                provider=self.name,
                code="server_error",
                status_code=status_code or 500,
            )

        return AIRetryableError(
            f"Gemini temporary error: {type(exc).__name__}",
            provider=self.name,
            code="connection_error",
            status_code=status_code if isinstance(status_code, int) else None,
        )

    def _extract_usage(self, resp: Any) -> dict[str, int]:
        meta = getattr(resp, "usage_metadata", None)
        if not meta:
            return {}
        return {
            "prompt_tokens": int(getattr(meta, "prompt_token_count", 0) or 0),
            "completion_tokens": int(getattr(meta, "candidates_token_count", 0) or 0),
            "total_tokens": int(getattr(meta, "total_token_count", 0) or 0),
        }

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None = None,
    ) -> AIResponse:
        client = self._get_client()
        config_kwargs: dict[str, Any] = {
            "system_instruction": system_prompt,
            "temperature": 0.15,
            "response_mime_type": "application/json",
        }
        if response_schema is not None:
            config_kwargs["response_schema"] = response_schema

        try:
            resp = client.models.generate_content(
                model=self.model,
                contents=user_prompt,
                config=types.GenerateContentConfig(**config_kwargs),
            )
            text = (getattr(resp, "text", None) or "").strip()
            if not text:
                raise AIRetryableError("Gemini returned an empty structured response.", provider=self.name, code="empty_response")
            return AIResponse(
                content=text,
                provider=self.name,
                model=self.model,
                usage=self._extract_usage(resp),
            )
        except Exception as exc:
            raise self._classify_exception(exc) from exc

    def generate_text(self, system_prompt: str, user_prompt: str) -> AIResponse:
        client = self._get_client()
        try:
            resp = client.models.generate_content(
                model=self.model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.2,
                ),
            )
            text = (getattr(resp, "text", None) or "").strip()
            if not text:
                raise AIRetryableError("Gemini returned an empty text response.", provider=self.name, code="empty_response")
            return AIResponse(
                content=text,
                provider=self.name,
                model=self.model,
                usage=self._extract_usage(resp),
            )
        except Exception as exc:
            raise self._classify_exception(exc) from exc

    def chat(
        self,
        messages: list[dict[str, str]],
        system_prompt: str | None = None,
        json_mode: bool = False,
    ) -> AIResponse:
        client = self._get_client()
        contents = []
        for m in messages:
            role = "model" if m.get("role") == "assistant" else "user"
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=m.get("content", ""))]))

        cfg_kwargs: dict[str, Any] = {"temperature": 0.15}
        if system_prompt:
            cfg_kwargs["system_instruction"] = system_prompt
        if json_mode:
            cfg_kwargs["response_mime_type"] = "application/json"

        try:
            resp = client.models.generate_content(
                model=self.model,
                contents=contents,
                config=types.GenerateContentConfig(**cfg_kwargs),
            )
            text = (getattr(resp, "text", None) or "").strip()
            if not text:
                raise AIRetryableError("Gemini returned an empty chat response.", provider=self.name, code="empty_response")
            return AIResponse(
                content=text,
                provider=self.name,
                model=self.model,
                usage=self._extract_usage(resp),
            )
        except Exception as exc:
            raise self._classify_exception(exc) from exc

    def health_check(self) -> dict[str, Any]:
        configured = bool(self.api_key)
        return {
            "provider": self.name,
            "configured": configured,
            "model": self.model,
            "status": "ready" if configured else "missing_api_key",
            "error": None if configured else "GEMINI_API_KEY is not set in backend environment.",
        }
