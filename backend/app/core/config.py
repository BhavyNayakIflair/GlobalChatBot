from functools import lru_cache
from pathlib import Path

from pydantic import field_validator, Field

    # NVIDIA NIM exposes an OpenAI-compatible chat API. Keep this credential
    # server-side; it is never returned by the admin API.
    nvidia_api_key: str = Field(default="", env="NVIDIA_API_KEY")
    nvidia_base_url: str | None = Field(default="https://integrate.api.nvidia.com/v1", env="NVIDIA_BASE_URL")
    nvidia_model: str = Field(default="nvidia/nemotron-3-super-120b-a12b", env="NVIDIA_MODEL")
    nvidia_parse_model: str = Field(default="nvidia/nemotron-3.5-parse", env="NVIDIA_PARSE_MODEL")
    nvidia_rerank_model: str = Field(default="nvidia/nemotron-3.5-rerank-8b", env="NVIDIA_RERANK_MODEL")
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
    access_token_expire_minutes: int = 60 * 24

    # LLM Providers
    default_llm_provider: str = "openai"
    default_llm_model: str = "gpt-4o-mini"
    openai_api_key: str = ""
    openai_base_url: str | None = None

    # NVIDIA NIM exposes an OpenAI-compatible chat API. Keep this credential
    # server-side; it is never returned by the admin API.
    nvidia_api_key: str = ""
    nvidia_base_url: str | None = "https://integrate.api.nvidia.com/v1"
    nvidia_model: str = "nvidia/nemotron-3-super-120b-a12b"
    nvidia_parse_model: str = "nvidia/nemotron-3.5-parse"
    nvidia_rerank_model: str = "nvidia/nemotron-3.5-rerank-8b"

    anthropic_api_key: str = ""
    anthropic_base_url: str | None = None
    anthropic_model: str = "claude-3-5-sonnet-20241022"

    gemini_api_key: str = ""
    gemini_base_url: str | None = None
    gemini_model: str = "gemini-1.5-flash"

    enable_provider_fallback: bool = True
    redis_url: str | None = "redis://localhost:6379/0"

    # Database connection pool settings
    db_pool_size: int = 20
    db_max_overflow: int = 10
    db_pool_timeout: int = 30
    db_pool_recycle: int = 1800


    # Embeddings for semantic search (pgvector). Provider "openai" falls back to the offline "hash"
    # embedder when no key is set; "none" disables vectors (keyword search only).
    # EMBEDDING_DIMENSIONS is baked into the knowledge_chunks.embedding column by the migration.
    embedding_provider: str = "openai"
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

    # Outgoing email (used by the email integration when it has no own SMTP settings).
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_tls: bool = True

    # Public widget protection
    rate_limit_per_minute: int = 30
    max_message_length: int = 2000
    history_limit: int = 20

    @field_validator(
        "default_llm_model", "default_llm_provider", "embedding_provider", "embedding_model", mode="before"
    )
    @classmethod
    def _empty_to_default(cls, value, info):
        if value in (None, ""):
            return cls.model_fields[info.field_name].default
        return value

    @field_validator(
        "openai_base_url", "nvidia_base_url", "embedding_base_url", "anthropic_base_url", "gemini_base_url", mode="before"
    )
    @classmethod
    def _empty_to_none(cls, value):
        return value or None

    @property
    def llm_provider(self) -> str:
        """Effective provider: falls back to the offline mock when no API key is set."""
        if self.default_llm_provider == "openai" and not self.openai_api_key:
            return "mock"
        if self.default_llm_provider == "nvidia" and not self.nvidia_api_key:
            return "mock"
        return self.default_llm_provider

    def validate_production_settings(self) -> None:
        """Raise RuntimeError if running in production with insecure defaults.

        Checks:
        * DEBUG must be False
        * secret_key must not be the placeholder
        * database_url must not contain the default password 'change_me'
        """
        if self.app_env != "development":
            insecure = []
            if self.debug:
                insecure.append("debug=True")
            if "replace_with_a_secure_random_secret" in self.secret_key:
                insecure.append("default secret_key")
            if "change_me" in self.database_url:
                insecure.append("default DB credentials")
            if insecure:
                raise RuntimeError(
                    f"Insecure configuration for production: {', '.join(insecure)}. "
                    "Set proper values before starting."
                )
        """Effective provider: falls back to the offline mock when no API key is set."""
        if self.default_llm_provider == "openai" and not self.openai_api_key:
            return "mock"
        return self.default_llm_provider


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
