from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Meow Memo"
    database_url: str = "sqlite+aiosqlite:///./data/meow_memo.db"
    app_secret_key: str = "dev-change-this-secret-key-at-least-32-chars"
    jwt_access_token_expire_minutes: int = 60
    jwt_refresh_token_expire_days: int = 14
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    default_short_memory_ttl_days: int = 7
    # For a computer whose proxy software answers DNS with 198.18.x.x. The proxy then decides
    # where a name leads, so the check against internal addresses no longer protects.
    trust_fake_ip_dns: bool = False

    # Built-in file storage: "local" (default) or "s3" (S3 / MinIO / Aliyun OSS / Cloudflare R2)
    storage_backend: str = "local"
    storage_local_dir: str = "./data/uploads"
    s3_endpoint_url: str | None = None
    s3_bucket: str | None = None
    s3_region: str = "us-east-1"
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_prefix: str = "meow-memo"
    s3_force_path_style: bool = True

    @field_validator("storage_backend")
    @classmethod
    def validate_storage_backend(cls, value: str) -> str:
        kind = value.strip().lower()
        if kind not in {"local", "s3", "oss", "r2"}:
            raise ValueError("STORAGE_BACKEND must be local, s3, oss or r2")
        return kind

    @property
    def normalized_storage_backend(self) -> str:
        return "local" if self.storage_backend == "local" else "s3"

    def ensure_upload_dir(self) -> Path:
        root = Path(self.storage_local_dir).resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    @property
    def normalized_database_url(self) -> str:
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            return "postgresql+asyncpg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+asyncpg://" + url[len("postgresql://") :]
        if url.startswith("sqlite:///") and not url.startswith("sqlite+aiosqlite:///"):
            return "sqlite+aiosqlite:///" + url[len("sqlite:///") :]
        return url

    @property
    def is_sqlite(self) -> bool:
        return self.normalized_database_url.startswith("sqlite")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def ensure_sqlite_dir(self) -> None:
        if not self.is_sqlite:
            return
        url = self.normalized_database_url
        prefix = "sqlite+aiosqlite:///"
        if not url.startswith(prefix):
            return
        raw_path = url[len(prefix) :]
        if raw_path in ("", ":memory:") or raw_path.startswith("file:"):
            return
        db_path = Path(raw_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
