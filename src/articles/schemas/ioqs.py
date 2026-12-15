from datetime import datetime
from typing import Annotated

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
)

PositiveInteger = Annotated[StrictInt, Field(gt=0)]
NonNegativeInteger = Annotated[StrictInt, Field(ge=0)]


class IOQSArticle(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
        frozen=True,
    )
    id: PositiveInteger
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


class IOQSArticlePage(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
        frozen=True,
    )
    current_page: PositiveInteger
    last_page: PositiveInteger
    per_page: PositiveInteger
    total: NonNegativeInteger

    from_position: PositiveInteger | None = Field(alias="from")
    to_position: PositiveInteger | None = Field(alias="to")

    data: tuple[IOQSArticle, ...]

    @field_validator("per_page", mode="before")
    @classmethod
    def normalize_page_size(cls, value: object) -> object:
        if isinstance(value, str) and value.isascii() and value.isdecimal():
            return int(value)

        return value
