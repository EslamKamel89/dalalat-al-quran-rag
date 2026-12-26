from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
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

    retrieval_top_n_chunks: int = Field(8, ge=1, le=100)
    retrieval_per_article: int = Field(3, ge=1, le=100)
    retrieval_token_budget: int = Field(6800, ge=1, le=100_000)
    retrieval_min_similarity: float = Field(0.35, ge=-1, le=1, allow_inf_nan=False)
    retrieval_candidate_limit: int = Field(24, ge=1, le=100)

    @field_validator(
        "retrieval_top_n_chunks",
        "retrieval_per_article",
        "retrieval_token_budget",
        "retrieval_min_similarity",
        "retrieval_candidate_limit",
        mode="before",
    )
    @classmethod
    def reject_boolean_limits(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("Retrieval limits cannot be booleans")
        return value

    @model_validator(mode="after")
    def validate_retrieval_limits(self) -> Self:
        if (
            not self.retrieval_per_article
            <= self.retrieval_top_n_chunks
            <= self.retrieval_candidate_limit
        ):
            raise ValueError(
                "Expected retrieval per_article <= top_n_chunks <= candidate_limit"
            )
        return self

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
    admin_email: str = Field("", validation_alias="ADMIN_EMAIL")
    admin_password_hash: SecretStr | None = Field(
        None, validation_alias="ADMIN_PASSWORD_HASH"
    )
    session_ttl_seconds: int = Field(86400, validation_alias="SESSION_TTL_SECONDS")

    public_origin: str = ""
    ip_rate_limit_enabled: bool = False
    login_window_seconds: int = 60
    login_max_attempts: int = 5

    @field_validator(
        "session_ttl_seconds",
        "login_window_seconds",
        "login_max_attempts",
        mode="before",
    )
    @classmethod
    def parse_login_integer(cls, value: object) -> int:
        # SESSION_TTL_SECONDS=bad disables login while public retrieval stays available.
        try:
            return int(str(value))
        except ValueError:
            return 0

    authorization_secret: SecretStr | None = None

    redis_connect_timeout_seconds: float = Field(
        default=3.0,
        gt=0,
        allow_inf_nan=False,
    )

    redis_socket_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        allow_inf_nan=False,
    )

    # One-time wait from created_at before an unstarted queued job can be
    # recovered manually. Job 42 created at 10:00 is eligible from 10:01.
    ingestion_recovery_grace_seconds: int = Field(default=60, gt=0)

    # Each accepted manual recovery restarts this wait for the same job.
    # If last_recovery_at is 10:01, the next request can be accepted at
    # 10:02 even if publication failed. Rejected requests leave it unchanged.
    ingestion_recovery_cooldown_seconds: int = Field(default=60, gt=0)

    # Refresh progress while the dashboard is visible and the window has focus.
    # After a 10:04 load, poll at 10:04:30. Job details stop polling once
    # the job completes, fails or is cancelled.
    ingestion_dashboard_poll_seconds: int = Field(default=30, gt=0)

    @model_validator(mode="after")
    def validate_chunking_settings(self) -> Self:
        if self.chunk_overlap_tokens >= self.chunk_size_tokens:
            raise ValueError("Chunk overlap must be smaller than chunk size")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore
