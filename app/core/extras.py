from typing import Self

from pydantic import Field, model_validator

from app.core.config import Config


def _check_deadlines(lock_ms: int, statement_ms: int) -> None:
    if statement_ms and lock_ms >= statement_ms:
        raise ValueError("LOCK_TIMEOUT_MS must be below STATEMENT_TIMEOUT_MS when both are enabled")


class DatabaseConfig(Config):
    DATABASE_URL: str

    # Conservative defaults per process. Tune for the database connection budget.
    POOL_SIZE: int = Field(default=5, gt=0)
    POOL_MAX_OVERFLOW: int = Field(default=2, ge=0)
    POOL_TIMEOUT: int = Field(default=5, ge=0)
    CONNECT_TIMEOUT: int = Field(default=5, ge=2)
    MIGRATION_LOCK_TIMEOUT_MS: int = Field(default=5_000, ge=0)
    STATEMENT_TIMEOUT_MS: int = Field(default=15_000, ge=0)
    LOCK_TIMEOUT_MS: int = Field(default=2_000, ge=0)
    POOL_RECYCLE: int = 1800
    # PostgreSQL ends a session that idles in a transaction longer than this (seconds).
    # 0 disables it. PgBouncer rejects the startup option; set the timeout on the role there.
    IDLE_IN_TRANSACTION_TIMEOUT: int = Field(default=60, ge=0)

    @model_validator(mode="after")
    def validate_deadlines(self) -> Self:
        _check_deadlines(self.LOCK_TIMEOUT_MS, self.STATEMENT_TIMEOUT_MS)
        return self


class AIConfig(Config):
    # Bedrock inference-profile ids are account- and region-specific — set the exact
    # ids enabled for your account. Defaults target EU inference profiles.
    BEDROCK_MODEL: str = "eu.anthropic.claude-sonnet-5-5"
    BEDROCK_REGION: str = "eu-central-1"

    AI_MAX_TOKENS: int = 8_192
    AI_REQUEST_LIMIT: int = 10
    AI_REQUEST_TOKEN_LIMIT: int = 200_000
    # Seconds without data from the model, per attempt. A plain request sends nothing until the output is
    # complete, so allow for AI_MAX_TOKENS. The Celery soft time limit caps the whole task.
    AI_REQUEST_TIMEOUT: float = Field(default=120, gt=0)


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
    def validate_limits(self) -> Self:
        _check_deadlines(self.WORKER_LOCK_TIMEOUT_MS, self.WORKER_STATEMENT_TIMEOUT_MS)
        if self.BROKER_VISIBILITY_TIMEOUT <= self.TASK_TIME_LIMIT:
            raise ValueError("BROKER_VISIBILITY_TIMEOUT must exceed TASK_TIME_LIMIT")
        return self


database_config = DatabaseConfig()
