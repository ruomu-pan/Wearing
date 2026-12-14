from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    app_name: str = "今天穿什么？"
    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://wardrobe:wardrobe@127.0.0.1:5432/wardrobe"
    llm_api_base: str = "https://api.deepseek.com"
    llm_api_key: str = ""
    llm_model: str = "deepseek-flash"
    embedding_provider: str = "sentence_transformers"
    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    embedding_dimensions: int = 512
    embedding_api_base: str = ""
    embedding_api_key: str = ""
    embedding_batch_size: int = 32
    embedding_version: str = ""
    frontend_origin: str = "http://localhost:3000"
    log_level: str = "INFO"
    upload_dir: str = "uploads"
    max_upload_bytes: int = 10 * 1024 * 1024
    cutout_provider: str = "rembg"
    jwt_secret: str = "development-only-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7
    auth_cookie_name: str = "aiwardrobe_session"
    auth_cookie_secure: bool = False
    auth_cookie_domain: str | None = None
    auth_cookie_samesite: str = "lax"
    auto_migrate: bool = True
    daily_recommendation_limit: int = 30
    daily_upload_limit: int = 60
    checkpoint_enabled: bool = True
    checkpoint_pool_min_size: int = 1
    checkpoint_pool_max_size: int = 5
    stale_run_seconds: int = 300
    context_max_tokens: int = 6000
    context_compaction_ratio: float = 0.72
    context_recent_messages: int = 8
    context_summary_max_chars: int = 1800
    context_tool_output_max_chars: int = 2500
    context_rag_snippet_max_chars: int = 500
    memory_max_items_per_profile: int = 30
    llm_max_retries: int = 2
    llm_timeout_seconds: float = 60.0
    storage_provider: str = "local"
    storage_bucket: str = ""
    storage_endpoint_url: str = ""
    storage_access_key: str = ""
    storage_secret_key: str = ""
    storage_region: str = "auto"
    storage_public_base_url: str = ""
    storage_prefix: str = "wardrobe"

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+asyncpg://", 1)
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+asyncpg://", 1)
        return value

    model_config = SettingsConfigDict(
        env_file=(
            str(PROJECT_ROOT / ".env"),
            str(BACKEND_ROOT / ".env"),
            ".env",
        ),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key)

    @property
    def effective_embedding_api_base(self) -> str:
        return self.embedding_api_base or self.llm_api_base

    @property
    def effective_embedding_api_key(self) -> str:
        return self.embedding_api_key or self.llm_api_key

    @property
    def effective_embedding_version(self) -> str:
        if self.embedding_version:
            return self.embedding_version
        return (
            f"{self.embedding_provider}:"
            f"{self.embedding_model}:"
            f"{self.embedding_dimensions}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
