"""The IOQS page envelope for endpoints with the same pagination contract."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

PositiveInteger = Annotated[StrictInt, Field(gt=0)]
NonNegativeInteger = Annotated[StrictInt, Field(ge=0)]


class IOQSRecord(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)
    id: PositiveInteger


class IOQSPage[Record: IOQSRecord](BaseModel):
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

    data: tuple[Record, ...]

    @field_validator("per_page", mode="before")
    @classmethod
    def normalize_page_size(cls, value: object) -> object:
        if isinstance(value, str) and value.isascii() and value.isdecimal():
            return int(value)

        return value
