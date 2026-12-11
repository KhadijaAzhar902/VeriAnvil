from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "EvalForge"
    app_version: str = "0.2.0"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://evalforge:evalforge@127.0.0.1:5432/evalforge"
    redis_url: str = "redis://127.0.0.1:6379/0"
    cors_origins: str = "http://localhost:3000"

    # Package storage (uploaded archives are stored by checksum and never extracted to disk)
    package_storage_dir: str = "./data/packages"

    # Archive safety limits (see docs/INGESTION.md)
    max_upload_bytes: int = 25 * 1024 * 1024
    max_uncompressed_bytes: int = 200 * 1024 * 1024
    max_file_bytes: int = 20 * 1024 * 1024
    max_file_count: int = 2000
    max_compression_ratio: float = 100.0
    max_path_length: int = 240
    max_path_depth: int = 12

    # QC execution
    qc_max_retries: int = 3
    qc_stale_run_seconds: int = 600

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
