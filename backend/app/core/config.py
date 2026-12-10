from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Resolve the backend environment file from the project layout rather than
    # the process working directory. This keeps `backend/.env` loaded when the
    # API is started from the repository root, VS Code, Docker, or `backend/`.
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Global Chatbot Platform"
    app_env: str = "development"
    debug: bool = True
    admin_cors_origins: list[str] = []  # e.g. ["https://admin.mycompany.com"]

    database_url: str = "postgresql+psycopg://chatbot_user:change_me@localhost:5434/chatbot_db"

    secret_key: str = "replace_with_a_secure_random_secret"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    # Registration & authentication (empty -> 'open' in development, 'invite_only' in production)
    registration_mode: str = ""  # open | invite_only | closed
    require_email_verification: bool = False
    bootstrap_owner_email: str = ""
    bootstrap_owner_password: str = ""
    bootstrap_company_name: str = ""

    # LLM Providers
    default_llm_provider: str = "openai"
    default_llm_model: str = "gpt-4o-mini"
    openai_api_key: str = ""
    openai_base_url: str | None = None

    # NVIDIA NIM exposes an OpenAI-compatible chat API. Keep this credential
    # server-side; it is never returned by the admin API.
    nvidia_api_key: str = ""
    nvidia_base_url: str | None = "https://integrate.api.nvidia.com/v1"
    nvidia_model: str = "nvidia/nemotron-3.5-bolt-e4b"
    nvidia_enable_thinking: bool = True
    nvidia_rerank_api_key: str = ""
    nvidia_rerank_base_url: str = "https://ai.api.nvidia.com/v1"
    nvidia_parse_model: str = "nvidia/nemotron-3.5-parse"
    nvidia_rerank_model: str = "nvidia/nemotron-3.5-rerank-8b"
    reranker_provider: str = "keyword"

    anthropic_api_key: str = ""
    anthropic_base_url: str | None = None
    anthropic_model: str = "claude-3-5-sonnet-20241022"

    gemini_api_key: str = ""
    gemini_base_url: str | None = None
    gemini_model: str = "gemini-1.5-flash"

    enable_provider_fallback: bool = False
    redis_url: str | None = "redis://localhost:6379/0"

    # Database connection pool settings
    db_pool_size: int = 20
    db_max_overflow: int = 10
    db_pool_timeout: int = 30
    db_pool_recycle: int = 1800


    # Embeddings for semantic search (pgvector). The offline "hash" embedder avoids requiring
    # a separate paid API; "openai" is opt-in and "none" disables vectors (keyword search only).
    # EMBEDDING_DIMENSIONS is baked into the knowledge_chunks.embedding column by the migration.
    embedding_provider: str = "hash"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    embedding_api_key: str = ""  # defaults to OPENAI_API_KEY
    embedding_base_url: str | None = None  # defaults to OPENAI_BASE_URL

    # Retrieval: "hybrid" (vector + keyword, fused), "vector" or "bm25".
    retrieval_mode: str = "hybrid"
    retrieval_top_k: int = 4
    # Vector matches below this cosine similarity are dropped (tune per embedding model).
    vector_min_similarity: float = 0.25

    # Public URL of this API, used to build widget embed snippets.
    public_base_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:5173"

    # Outbound HTTP policy (for webhooks, custom API tools, knowledge URLs)
    outbound_allowed_hosts: str = ""
    outbound_allow_http: bool = False

    # Fernet key(s) for encrypting integration secrets at rest (comma-separated, primary first)
    integration_encryption_key: str = ""

    # Conversation idle timeout before emitting conversation.ended
    conversation_idle_timeout_minutes: int = 30

    # Login throttling & lockout
    login_attempts_limit: int = 10
    login_attempt_window: int = 300
    login_lockout_seconds: int = 900

    # Outgoing email (used by the email integration when it has no own SMTP settings).
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_tls: bool = True
    smtp_mode: str = "default"  # default | none | starttls | ssl

    # AI Safety, Resilience & Plan Quotas
    require_tool_confirmation: bool | None = None  # defaults to False in development, True in production
    max_tool_calls_per_conversation: int = 10
    max_output_tokens: int = 4096
    pii_redact_logs: bool = True
    llm_timeout_seconds: float = 30.0
    llm_circuit_breaker_threshold: int = 5
    llm_circuit_breaker_cooldown_seconds: int = 60
    fallback_provider_order: str = "nvidia,openai,anthropic,gemini"
    model_allowlist_by_plan: dict[str, list[str]] = {}

    # Knowledge ingestion & crawling
    knowledge_max_upload_bytes: int = 10 * 1024 * 1024  # 10 MB
    crawl_max_pages: int = 25
    crawl_max_depth: int = 2

    # Observability & caching
    log_format: str = ""  # json | text (defaults to json outside development)
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = 0.1
    metrics_token: str = ""
    hot_config_cache_ttl_seconds: int = 60

    # Billing (Stripe, disabled by default)
    billing_enabled: bool = False
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_price_pro: str = ""
    stripe_price_business: str = ""

    # Real Booking Provider (defaults to 'link'; set 'calcom' for Cal.com API v2)
    booking_provider: str = "link"
    calcom_api_key: str = ""
    calcom_event_type_id: str = ""
    calcom_base_url: str = "https://api.cal.com/v2"

    # Public widget protection
    rate_limit_per_minute: int = 30
    trusted_proxy_ips: list[str] = []
    chatbot_daily_message_quota: int = 1000
    max_message_length: int = 2000
    history_limit: int = 20
    turnstile_site_key: str = ""
    turnstile_secret_key: str = ""

    @field_validator(
        "default_llm_model",
        "default_llm_provider",
        "embedding_provider",
        "embedding_model",
        "reranker_provider",
        mode="before",
    )
    @classmethod
    def _empty_to_default(cls, value, info):
        if value in (None, ""):
            return cls.model_fields[info.field_name].default
        return value

    @field_validator(
        "openai_base_url",
        "nvidia_base_url",
        "nvidia_rerank_base_url",
        "embedding_base_url",
        "anthropic_base_url",
        "gemini_base_url",
        mode="before",
    )
    @classmethod
    def _empty_to_none(cls, value):
        return value or None

    @property
    def effective_require_tool_confirmation(self) -> bool:
        if self.require_tool_confirmation is not None:
            return self.require_tool_confirmation
        return self.app_env != "development"

    @property
    def effective_registration_mode(self) -> str:
        """Default to invite_only in production unless explicitly overridden."""
        mode = (self.registration_mode or "").strip().lower()
        if mode in ("open", "invite_only", "closed"):
            return mode
        return "open" if self.app_env == "development" else "invite_only"

    @property
    def llm_provider(self) -> str:
        """Effective provider: falls back to the offline mock when no API key is set."""
        if self.default_llm_provider == "openai" and not self.openai_api_key:
            return "mock"
        if self.default_llm_provider == "nvidia" and not self.nvidia_api_key:
            return "mock"
        return self.default_llm_provider

    def validate_production_settings(self) -> None:
        """Raise RuntimeError if running in production with insecure or incomplete configuration."""
        if bool(self.turnstile_site_key) != bool(self.turnstile_secret_key):
            raise RuntimeError("Turnstile requires both TURNSTILE_SITE_KEY and TURNSTILE_SECRET_KEY.")
        if self.app_env != "development":
            insecure = []
            if self.debug:
                insecure.append("debug=True")
            if "replace_with_a_secure_random_secret" in self.secret_key or len(self.secret_key) < 32:
                insecure.append("weak or default secret_key")
            if "change_me" in self.database_url:
                insecure.append("default DB credentials")
            if not self.integration_encryption_key.strip():
                insecure.append("missing INTEGRATION_ENCRYPTION_KEY")
            else:
                from cryptography.fernet import Fernet
                for k in self.integration_encryption_key.split(","):
                    k = k.strip()
                    if k:
                        try:
                            Fernet(k.encode("ascii"))
                        except Exception:
                            insecure.append("invalid INTEGRATION_ENCRYPTION_KEY")
                            break
            if not self.public_base_url.startswith("https://") or "localhost" in self.public_base_url:
                insecure.append("PUBLIC_BASE_URL must be a non-localhost https:// URL")
            if not self.frontend_url.startswith("https://") or "localhost" in self.frontend_url:
                insecure.append("FRONTEND_URL must be a non-localhost https:// URL")
            if not self.admin_cors_origins or any("*" in o for o in self.admin_cors_origins):
                insecure.append("ADMIN_CORS_ORIGINS must list explicit origin(s)")
            if not self.trusted_proxy_ips:
                insecure.append("TRUSTED_PROXY_IPS must be configured behind reverse proxy")
            if self.smtp_host and self.smtp_user and not self.smtp_password:
                insecure.append("SMTP_PASSWORD missing for configured SMTP_USER")
            if self.sentry_dsn and not self.sentry_dsn.startswith("https://"):
                insecure.append("SENTRY_DSN must be an https:// DSN")
            if self.billing_enabled and (not self.stripe_secret_key or not self.stripe_webhook_secret):
                insecure.append("STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET are required when BILLING_ENABLED=true")
            if insecure:
                raise RuntimeError(
                    f"Insecure configuration for production: {', '.join(insecure)}. "
                    "Set proper values before starting."
                )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
