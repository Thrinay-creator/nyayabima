from pathlib import Path
import secrets
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "NyayaBima API"
    APP_VERSION: str = "1.2.0"
    ENVIRONMENT: str = "development"  # "development" | "staging" | "production"
    DEBUG: bool = False

    # Database: Supabase Free PostgreSQL (or local PostgreSQL with pgvector)
    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/nyayabima"

    # Security & Anonymous Sessions
    JWT_SECRET: str = ""
    JWT_ALGORITHM: str = "HS256"
    SESSION_TTL_DAYS: int = 7
    SESSION_COOKIE_NAME: str = "nyayabima_session"
    COOKIE_SECURE: bool = False  # Enforced true in staging/production

    # Public-access abuse protection & retention limits
    MAX_CASES_PER_SESSION: int = 5
    MAX_DOCS_PER_CASE: int = 6
    MAX_AI_REQUESTS_PER_SESSION: int = 25

    # Private document storage ("local" or "postgres_bytea")
    STORAGE_BACKEND: str = "local"
    PRIVATE_STORAGE_DIR: Path = Path("./storage/private_docs")
    MAX_UPLOAD_SIZE_MB: int = 10
    MAX_TOTAL_STORAGE_MB: int = 250
    STORAGE_WARNING_THRESHOLD_PCT: int = 80

    # Scheduled cleanup & proxy trust
    CLEANUP_CRON_TOKEN: str = ""
    TRUSTED_PROXY_IPS: str = ""
    PREWARM_MODELS: bool = True

    # Multi-Provider Free-Tier AI Configuration
    AI_PROVIDER_MODE: str = "fallback"  # "fallback" | "primary_only"
    AI_PRIMARY_PROVIDER: str = "gemini"  # "gemini" | "groq"
    AI_FALLBACK_PROVIDER: str = "groq"   # "groq" | "gemini" | ""
    AI_ENABLE_FALLBACK: bool = True

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"

    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-20b"

    AI_MAX_RETRIES: int = 2
    AI_REQUEST_TIMEOUT: int = 60
    AI_CIRCUIT_BREAKER_THRESHOLD: int = 3
    AI_CIRCUIT_BREAKER_RESET_SECONDS: int = 60

    # Local Embeddings & Reranker (HuggingFace Sentence-Transformers)
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    RERANKER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    # OCR Configuration
    TESSERACT_CMD: str = ""
    OCR_LANGUAGES: str = "eng"  # e.g. "eng+hin+tel" in staging/production

    # CORS
    FRONTEND_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Rate limiting (requests per minute per IP/user)
    RATE_LIMIT_PER_MINUTE: int = 60

    @property
    def is_hosted_env(self) -> bool:
        return self.ENVIRONMENT.lower() in {"staging", "production"}

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def max_total_storage_bytes(self) -> int:
        return self.MAX_TOTAL_STORAGE_MB * 1024 * 1024

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.FRONTEND_ORIGINS.split(",") if o.strip()]

    def validate_security_config(self) -> None:
        """Fail fast on insecure secrets/flags in staging or production; generate ephemeral dev secret only locally."""
        placeholder_prefixes = ("change-this", "dev-only", "your-", "replace-")
        secret = (self.JWT_SECRET or "").strip()

        if self.is_hosted_env:
            if not secret or len(secret) < 32 or secret.lower().startswith(placeholder_prefixes):
                raise ValueError(
                    "JWT_SECRET must be set to a strong random secret (>= 32 chars) in staging/production."
                )
            if self.DEBUG:
                raise ValueError("DEBUG must be false in staging/production.")
            if not self.COOKIE_SECURE:
                raise ValueError("COOKIE_SECURE must be true in staging/production.")
            if "*" in self.cors_origins_list:
                raise ValueError("Wildcard '*' is not allowed in FRONTEND_ORIGINS in staging/production.")
            if "*" in [ip.strip() for ip in self.TRUSTED_PROXY_IPS.split(",") if ip.strip()]:
                raise ValueError("Wildcard '*' is not allowed in TRUSTED_PROXY_IPS in staging/production.")
        else:
            if not secret:
                self.JWT_SECRET = secrets.token_urlsafe(48)

    def validate_ai_config(self) -> list[str]:
        """Validate AI provider configuration at startup without logging secrets."""
        warnings: list[str] = []
        valid_providers = {"gemini", "groq"}
        if self.AI_PROVIDER_MODE not in {"fallback", "primary_only"}:
            raise ValueError(
                f"Invalid AI_PROVIDER_MODE '{self.AI_PROVIDER_MODE}'. Expected 'fallback' or 'primary_only'."
            )
        if self.AI_PRIMARY_PROVIDER not in valid_providers:
            raise ValueError(
                f"Invalid AI_PRIMARY_PROVIDER '{self.AI_PRIMARY_PROVIDER}'. Expected 'gemini' or 'groq'."
            )
        if self.AI_FALLBACK_PROVIDER and self.AI_FALLBACK_PROVIDER not in valid_providers:
            raise ValueError(
                f"Invalid AI_FALLBACK_PROVIDER '{self.AI_FALLBACK_PROVIDER}'. Expected 'gemini', 'groq', or empty."
            )
        if self.AI_MAX_RETRIES < 0 or self.AI_REQUEST_TIMEOUT <= 0:
            raise ValueError("AI_MAX_RETRIES must be >= 0 and AI_REQUEST_TIMEOUT must be > 0.")
        if not self.GEMINI_API_KEY and not self.GROQ_API_KEY:
            warnings.append("Neither GEMINI_API_KEY nor GROQ_API_KEY is configured.")
        return warnings


settings = Settings()
