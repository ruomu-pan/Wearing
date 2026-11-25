from functools import lru_cache
from pathlib import Path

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
    embedding_provider: str = "local_fallback"
    embedding_model: str = ""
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


@lru_cache
def get_settings() -> Settings:
    return Settings()
