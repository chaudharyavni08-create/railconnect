import logging
import secrets
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

_PLACEHOLDER_SECRET = "replace-with-a-strong-random-secret-key"


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "RailConnect API"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: Literal["development", "test", "production"] = "development"
    DEBUG: bool = True

    DATABASE_URL: str = "sqlite:///./railconnect.db"

    SECRET_KEY: str = Field(default="")
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    RESET_TOKEN_EXPIRE_MINUTES: int = 15

    # Optional initial admin bootstrap from environment variables
    INITIAL_ADMIN_EMAIL: str | None = None
    INITIAL_ADMIN_PASSWORD: str | None = None
    INITIAL_ADMIN_NAME: str = "Railway Admin"

    @model_validator(mode="after")
    def validate_secret_key(self) -> "Settings":
        if not self.SECRET_KEY or self.SECRET_KEY == _PLACEHOLDER_SECRET:
            if self.ENVIRONMENT == "production":
                raise ValueError(
                    "SECRET_KEY must be explicitly set to a strong random value in production."
                )
            # Generate an ephemeral runtime secret for local dev/test when unset
            object.__setattr__(self, "SECRET_KEY", secrets.token_urlsafe(32))
            if self.ENVIRONMENT == "development":
                logger.warning(
                    "SECRET_KEY is not set; generated an ephemeral development secret for this process."
                )
        return self


settings = Settings()
