from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "EvalForge"
    app_version: str = "0.5.0"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://evalforge:evalforge@127.0.0.1:5432/evalforge"
    redis_url: str = "redis://127.0.0.1:6379/0"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"  # explicit, comma-separated; never "*"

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

    # --- Sandboxed execution (Phase 3) ---------------------------------------------------------------------------
    # Operator token guarding execution endpoints. Empty => execution endpoints are disabled (503).
    operator_token: str = ""
    exec_enabled: bool = True
    # Docker endpoint used ONLY by the exec worker (never the API). Typically a restricted socket proxy.
    exec_docker_host: str = ""
    exec_runtime_image: str = "evalforge/runtime-py312:1"
    exec_trusted_sha256: str = ""  # extra comma-separated package checksums trusted for execution (bundled fixtures are built in)
    # Scheduling / capacity (shared across all exec workers through Redis)
    exec_max_concurrent: int = 6
    exec_total_cpus: float = 6.0
    exec_total_memory_mb: int = 4096
    exec_worker_concurrency: int = 6
    # Per-job defaults and hard ceilings (requests above a ceiling are rejected, never silently clamped)
    exec_default_timeout_s: int = 60
    exec_default_memory_mb: int = 256
    exec_default_cpus: float = 1.0
    exec_max_timeout_s: int = 300
    exec_max_memory_mb: int = 2048
    exec_max_cpus: float = 4.0
    exec_pids_limit: int = 256
    exec_disk_mb: int = 64
    exec_max_log_bytes: int = 65536
    exec_default_repeats: int = 3
    exec_max_repeats: int = 20
    exec_job_max_retries: int = 3
    exec_stale_job_seconds: int = 900

    # --- Phase 4: LLM evaluation. Credentials are server-side only (SecretStr) and never serialised or logged. ---
    openai_api_key: SecretStr | None = None
    openai_base_url: str = "https://api.openai.com"
    anthropic_api_key: SecretStr | None = None
    anthropic_base_url: str = "https://api.anthropic.com"
    gemini_api_key: SecretStr | None = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    openai_compat_base_url: str = ""
    openai_compat_api_key: SecretStr | None = None
    ollama_base_url: str = ""  # e.g. http://host.docker.internal:11434 ; empty = not configured
    llm_billable_enabled: bool = False  # master switch: external (billable) providers are refused unless true AND the run is approved
    llm_max_concurrent_per_provider: int = 4
    llm_request_timeout_s: int = 60
    llm_max_retries: int = 3
    llm_max_retry_wait_s: float = 20.0
    llm_pricing_json: str = "{}"  # {"provider/model": {"input_per_mtok": 1.0, "output_per_mtok": 2.0}}
    llm_max_response_chars: int = 100_000
    eval_max_trials_per_run: int = 2000
    eval_stale_trial_seconds: int = 900
    eval_worker_concurrency: int = 8
    # Providers whose generated code may be executed in the sandbox. Until stronger isolation (gVisor / microVM) exists this is
    # limited to the deterministic mock provider (predefined outputs). Widening it is an explicit operator decision.
    model_code_exec_providers: str = "mock"

    @property
    def model_code_exec_provider_list(self) -> list[str]:
        return [p.strip() for p in self.model_code_exec_providers.split(",") if p.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
