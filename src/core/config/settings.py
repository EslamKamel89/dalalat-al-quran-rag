from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Load shared application settings from process environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    environment: Literal["development", "production"] = "development"
    show_openapi: bool = False
    pr_debug: bool = False
    ioqs_log_payload: bool = False
    postgres_host: str = Field("localhost", validation_alias="POSTGRES_HOST")
    postgres_port: int = Field(5432, ge=1, le=65535, validation_alias="POSTGRES_PORT")
    postgres_db: str = Field("dalalat", validation_alias="POSTGRES_DB")
    postgres_user: str = Field("dalalat", validation_alias="POSTGRES_USER")
    postgres_password: SecretStr | None = Field(
        None, validation_alias="POSTGRES_PASSWORD"
    )
    ioqs_page_size: int = Field(default=10, ge=1)
    ioqs_timeout_seconds: float = Field(
        default=60.0,
        gt=0,
        allow_inf_nan=False,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore
