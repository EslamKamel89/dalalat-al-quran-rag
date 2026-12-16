from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Text, text
from sqlalchemy.dialects.postgresql import ENUM
from sqlmodel import Field, SQLModel

from src.articles.models.storage import SOURCE_TYPE, SourceType
from src.articles.services.lifecycle import MirrorAction


class IngestionJobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


JOB_STATUS = ENUM(
    IngestionJobStatus,
    name="ingestion_job_status",
    values_callable=lambda members: [member.value for member in members],
)
MIRROR_ACTION = ENUM(
    MirrorAction,
    name="mirror_action",
    values_callable=lambda members: [member.value for member in members],
)


class IngestionJob(SQLModel, table=True):
    __tablename__ = "ingestion_jobs"  # pyright: ignore[reportAssignmentType]

    id: int | None = Field(default=None, primary_key=True, sa_type=BigInteger)
    source_type: SourceType = Field(sa_type=SOURCE_TYPE)
    status: IngestionJobStatus = Field(sa_type=JOB_STATUS)
    next_page: int = Field(default=1, sa_column_kwargs={"server_default": text("1")})
    page_size: int
    expected_total: int | None = None
    started_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    inventory_complete: bool = Field(
        default=False, sa_column_kwargs={"server_default": text("false")}
    )
    attempts: int = Field(default=0, sa_column_kwargs={"server_default": text("0")})
    created_at: datetime = Field(sa_type=DateTime(timezone=True))
    finished_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))


class IngestionJobItem(SQLModel, table=True):
    __tablename__ = "ingestion_job_items"  # pyright: ignore[reportAssignmentType]

    # Why separate action, is_missing, and failed?
    # Each describes a different aspect of an article's processing outcome.
    # action: MirrorAction | None
    # is_missing: bool
    # failed: bool
    #
    # Scenario                               action  is_missing  failed
    # Successfully inserted                  INSERT  False       False
    # Missing upstream                       None    True        False
    # Insertion failed                       None    False       True
    # Inserted but indexing failed (future)  INSERT  False       True
    #
    # The database CheckConstraint rejects inconsistent combinations.
    # Missing articles also require a local ID (source_id) and an ingestion
    # snapshot (snapshot_ingested_at) to preserve the pre-deletion state.
    __table_args__ = (
        CheckConstraint(
            """
            (is_missing AND source_id IS NOT NULL AND snapshot_ingested_at IS NOT NULL
             AND action IS NULL AND NOT failed)
            OR (NOT is_missing AND ((action IS NOT NULL AND source_id IS NOT NULL)
                                    OR (action IS NULL AND failed)))
            """,
            name="ck_ingestion_job_items_outcome",
        ),
    )

    job_id: int = Field(
        primary_key=True, sa_type=BigInteger, foreign_key="ingestion_jobs.id"
    )
    source_type: SourceType = Field(primary_key=True, sa_type=SOURCE_TYPE)
    upstream_id: int = Field(primary_key=True, sa_type=BigInteger)
    source_id: int | None = Field(default=None, sa_type=BigInteger)
    title: str = Field(sa_type=Text)
    action: MirrorAction | None = Field(default=None, sa_type=MIRROR_ACTION)
    snapshot_ingested_at: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True)
    )
    snapshot_deleted_at: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True)
    )
    is_missing: bool = Field(
        default=False, sa_column_kwargs={"server_default": text("false")}
    )
    failed: bool = Field(
        default=False, sa_column_kwargs={"server_default": text("false")}
    )
