from typing import Literal, Self

from pydantic import Field, IPvAnyNetwork, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

################################################################################
# base config #
################################################################################


class Config(BaseSettings):
    VERSION: str = "0.0.1"
    ENVIRONMENT: Literal["development", "local", "staging", "production"] = "development"
    LOG_LEVEL: str = "INFO"

    # SENTRY_DSN: str | None = None
    # SENTRY_RELEASE: str | None = None

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def is_staging(self) -> bool:
        return self.ENVIRONMENT == "staging"

    @property
    def is_development(self) -> bool:
        return self.ENVIRONMENT in ("development", "local")


################################################################################
# domain-specific configs #
################################################################################


class DatabaseConfig(Config):
    DATABASE_URL: str

    # Conservative defaults per process. Tune for the database connection budget.
    POOL_SIZE: int = 5
    POOL_MAX_OVERFLOW: int = 2
    POOL_TIMEOUT: int = Field(default=30, ge=0)
    STATEMENT_TIMEOUT_MS: int = Field(default=15_000, ge=0)
    LOCK_TIMEOUT_MS: int = Field(default=2_000, ge=0)
    POOL_RECYCLE: int = 1800
    # PostgreSQL ends a session that idles in a transaction longer than this (seconds).
    # 0 disables it. PgBouncer rejects the startup option; set the timeout on the role there.
    IDLE_IN_TRANSACTION_TIMEOUT: int = Field(default=60, ge=0)


class AIConfig(Config):
    # Bedrock inference-profile ids are account- and region-specific — set the exact
    # ids enabled for your account. Defaults target EU inference profiles.
    BEDROCK_MODEL: str = "eu.anthropic.claude-sonnet-5-5"
    BEDROCK_REGION: str = "eu-central-1"

    AI_MAX_TOKENS: int = 8_192
    AI_REQUEST_LIMIT: int = 10
    AI_REQUEST_TOKEN_LIMIT: int = 200_000
    # Deadline in seconds for one model request. The Celery soft time limit caps the whole task.
    AI_REQUEST_TIMEOUT: float = Field(default=60, gt=0)


################################################################################
# application configs #
################################################################################


class ApiConfig(Config):
    SHOW_DOCS: bool | None = None
    READY_TIMEOUT: float = Field(default=1, gt=0)
    CORS_ORIGINS: list[str] = []
    # Per client IP and API process; 0 disables the limit. Strict or shared limits belong at the edge.
    RATE_LIMIT_PER_MINUTE: int = Field(default=1000, ge=0)
    # JSON list of addresses or CIDR networks, e.g. ["203.0.113.7", "198.51.100.0/24"].
    BLOCKED_IPS: list[IPvAnyNetwork] = []

    @model_validator(mode="after")
    def set_environment_defaults(self) -> Self:
        if self.SHOW_DOCS is None:
            self.SHOW_DOCS = self.is_development
        return self


class CeleryConfig(Config):
    REDIS_URL: str = "redis://localhost:6379/0"
    WORKER_STATEMENT_TIMEOUT_MS: int = Field(default=60_000, ge=0)
    WORKER_LOCK_TIMEOUT_MS: int = Field(default=5_000, ge=0)
    PUBLISH_MAX_IN_FLIGHT: int = Field(default=12, gt=0)
    TASK_TIME_LIMIT: int = Field(default=600, ge=2)
    BROKER_VISIBILITY_TIMEOUT: int = Field(default=3600, gt=0)
    # One task at a time per worker process — scale out by running more worker
    # containers, not by raising per-worker concurrency. Override via env if needed.
    WORKER_CONCURRENCY: int = Field(default=1, gt=0)
    WORKER_MAX_TASKS_PER_CHILD: int = Field(default=1000, gt=0)

    @model_validator(mode="after")
    def validate_visibility_timeout(self) -> Self:
        if self.BROKER_VISIBILITY_TIMEOUT <= self.TASK_TIME_LIMIT:
            raise ValueError("BROKER_VISIBILITY_TIMEOUT must exceed TASK_TIME_LIMIT")
        return self


################################################################################
# global config instances #
################################################################################

settings = Config()
database_config = DatabaseConfig()
