from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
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
    pr_bidi: bool = True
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
    indexing_batch_size: int = Field(default=10, ge=1, le=500)
    # 640 tokens equal approximately 843 characters
    chunk_size_tokens: int = Field(
        default=640,
        ge=64,
    )
    # 64 tokens equal approximately 84 characters
    chunk_overlap_tokens: int = Field(
        default=64,
        ge=0,
    )

    openai_api_key: SecretStr | None = None

    active_embedding_model: str = Field(
        default="openai-large-v1",
        min_length=1,
    )

    embedding_batch_size: int = Field(
        default=32,
        ge=1,
        le=32,
    )
    embedding_concurrency: int = Field(
        default=2,
        ge=1,
        le=8,
    )

    embedding_timeout_seconds: float = Field(
        default=60.0,
        gt=0,
        allow_inf_nan=False,
    )

    @model_validator(mode="after")
    def validate_chunking_settings(self) -> Self:
        if self.chunk_overlap_tokens >= self.chunk_size_tokens:
            raise ValueError("Chunk overlap must be smaller than chunk size")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore
