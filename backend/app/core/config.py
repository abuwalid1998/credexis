"""Runtime configuration loaded from environment variables.

Only infrastructure-level settings live here. Business configuration
(institution profile, workflow SLAs, agents, integrations, products ...) is
stored in the database and managed from the Admin / Credit consoles.
"""
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="CREDEXIS_", extra="ignore")

    app_name: str = "Credexis"
    environment: str = "development"  # development | staging | production
    api_prefix: str = "/api/v1"

    secret_key: str = "change-me-in-production-please-32+chars"
    # Fernet key (urlsafe base64, 32 bytes). Derived from secret_key when empty.
    encryption_key: str = ""
    access_token_minutes: int = 480

    database_url: str = "sqlite:///./credexis.db"
    redis_url: str = "redis://localhost:6379/0"
    # celery: jobs go to the worker (production) | thread: in-process background thread (dev)
    # sync: run immediately inside the request (tests)
    task_mode: str = "thread"

    storage_dir: Path = Path("./data/storage")
    max_upload_mb: int = 25
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173", "http://localhost:8080"])

    # Bootstrap
    first_admin_email: str = "admin@credexis.local"
    first_admin_password: str = "ChangeMe!2026"
    seed_demo_data: bool = True
    demo_password: str = "Demo@2026"

    # Optional bootstrap of the LLM integration (can be set later from Admin console)
    anthropic_api_key: str = ""

    log_level: str = "INFO"
    # Create tables and seed on API start-up. Turn off when a separate init job runs
    # (docker-compose `init` service) so several API replicas do not race.
    init_on_startup: bool = True

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


_INSECURE = {"change-me-in-production-please-32+chars", "ChangeMe!2026", "Demo@2026"}


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.environment == "production":
        problems = []
        if s.secret_key in _INSECURE or len(s.secret_key) < 32 or s.secret_key.upper().startswith("CHANGE"):
            problems.append("CREDEXIS_SECRET_KEY must be a random value of at least 32 characters")
        if s.first_admin_password in _INSECURE:
            problems.append("CREDEXIS_FIRST_ADMIN_PASSWORD must be changed")
        if s.is_sqlite:
            problems.append("CREDEXIS_DATABASE_URL must point to PostgreSQL")
        if problems:
            raise RuntimeError("Refusing to start in production: " + "; ".join(problems))
    return s


settings = get_settings()
