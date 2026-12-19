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


class ApiConfig(Config):
    SHOW_DOCS: bool | None = None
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


settings = Config()
