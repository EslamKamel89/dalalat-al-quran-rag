from datetime import datetime

from pydantic import (
    AwareDatetime,
    StrictInt,
    field_validator,
)

from src.ingestion.schemas.ioqs import IOQSPage, IOQSRecord


class IOQSArticle(IOQSRecord):
    name: str
    description: str | None

    seq: StrictInt | None
    series: StrictInt | None
    parent: StrictInt | None
    enabled: bool | None
    created_at: AwareDatetime | None
    updated_at: AwareDatetime | None
    deleted_at: AwareDatetime | None

    @field_validator("enabled", mode="before")
    @classmethod
    def validate_enabled(cls, value: object) -> bool | None:
        if value is None or isinstance(value, bool):
            return value

        if type(value) is int and value in (0, 1):
            return bool(value)

        raise ValueError("enabled must be zero, one, boolean, or null")

    @field_validator(
        "created_at",
        "updated_at",
        "deleted_at",
        mode="before",
    )
    @classmethod
    def validate_timestamp(cls, value: object) -> object:
        if value is None or isinstance(value, (str, datetime)):
            return value
        raise ValueError("Expected an ISO timestamp or null")


class IOQSArticlePage(IOQSPage[IOQSArticle]):
    """IOQS pagination with validated article records."""
