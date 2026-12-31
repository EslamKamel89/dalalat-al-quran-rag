"""Private question history. Retain identifiers even after the source is removed."""

from datetime import UTC, datetime
from typing import Literal, NotRequired, TypedDict

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

Outcome = Literal["success", "empty", "failed"]


class SavedMatch(TypedDict):
    chunk_id: int
    score: float
    source_type: NotRequired[str]


class RetrievalRecord(SQLModel, table=True):
    __tablename__ = "retrieval_history"  # type: ignore
    __table_args__ = (
        CheckConstraint(
            "channel IN ('public', 'api', 'mcp')", name="ck_retrieval_channel"
        ),
        CheckConstraint(
            "outcome IN ('success', 'empty', 'failed')", name="ck_retrieval_outcome"
        ),
        CheckConstraint(
            "jsonb_typeof(matches) = 'array' AND (outcome = 'success') = (jsonb_array_length(matches) > 0)",
            name="ck_retrieval_matches",
        ),
    )

    id: int | None = Field(default=None, primary_key=True, sa_type=BigInteger)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True)
    )
    channel: str = Field(sa_type=Text)
    outcome: str = Field(sa_type=Text)
    question: str = Field(sa_type=Text)
    # Request 42 keeps chunk 91 ahead of 17 even if 91 is deleted later.
    matches: list[SavedMatch] = Field(default_factory=list, sa_type=JSONB)
    # NULL identifies the original article-only shape, including pre-upgrade rows.
    resource_outcomes: dict[str, Outcome] | None = Field(
        default=None, sa_type=JSONB(none_as_null=True)
    )
