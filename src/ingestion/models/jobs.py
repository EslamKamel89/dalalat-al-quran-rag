from datetime import datetime
from enum import StrEnum
from typing import Literal

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Text, text
from sqlalchemy.dialects.postgresql import ENUM
from sqlmodel import Field, SQLModel

from src.articles.models.storage import SOURCE_TYPE, SourceType
from src.articles.services.lifecycle import MirrorAction


class IngestionMode(StrEnum):
    """Determine which phases an ingestion job should execute."""

    SYNC_ONLY = "sync_only"
    PREPARE_ONLY = "prepare_only"
    CHUNK_ONLY = "chunk_only"
    EMBED_ONLY = "embed_only"
    FULL = "full"


class IngestionPhase(StrEnum):
    """Identify the current or last attempted processing phase."""

    SYNCHRONIZE = "synchronize"
    PREPARE = "prepare"
    CHUNK = "chunk"
    EMBED = "embed"


class IngestionJobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


RepairStatus = Literal[IngestionJobStatus.CANCELLED, IngestionJobStatus.FAILED]


INGESTION_MODE = ENUM(
    IngestionMode,
    name="ingestion_mode",
    # IngestionMode.CHUNK_ONLY → "chunk_only" in PostgreSQL.
    values_callable=lambda members: [member.value for member in members],
)

INGESTION_PHASE = ENUM(
    IngestionPhase,
    name="ingestion_phase",
    # IngestionPhase.SYNCHRONIZE → "synchronize" in PostgreSQL.
    values_callable=lambda members: [member.value for member in members],
)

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
    # A job waits in QUEUED, executes in RUNNING and ends as
    # COMPLETED, FAILED or CANCELLED.
    # job.phase identifies the current or last attempted processing phase.
    # article.indexing_status tracks the article's last successful processing milestone.
    #
    # A job becomes COMPLETED after finishing all phases requested by its mode:
    # SYNC_ONLY  → SYNCHRONIZE
    # PREPARE_ONLY → PREPARE
    # CHUNK_ONLY → CHUNK
    # EMBED_ONLY → EMBED
    # FULL       → EMBED
    #
    # Example: a COMPLETED CHUNK_ONLY job leaves eligible articles CHUNKED,
    # ready for a subsequent EMBED_ONLY job to promote them to INDEXED.

    # Job 42 requests CHUNK_ONLY. Its mode stays CHUNK_ONLY
    # while phase advances from SYNCHRONIZE to PREPARE to CHUNK.
    mode: IngestionMode = Field(
        default=IngestionMode.FULL,
        sa_type=INGESTION_MODE,
        nullable=False,
        sa_column_kwargs={"server_default": text("'full'")},
    )

    # No default: the initial phase depends on the requested mode.
    # EMBED_ONLY starts with EMBED; all other modes start with SYNCHRONIZE.
    phase: IngestionPhase = Field(
        sa_type=INGESTION_PHASE,
        nullable=False,
    )

    # Job 42 starts with embedding_model_id=None until registry selection.
    embedding_model_id: int | None = Field(
        default=None, sa_type=BigInteger, foreign_key="embedding_models.id"
    )
    status: IngestionJobStatus = Field(sa_type=JOB_STATUS)

    next_page: int = Field(default=1, sa_column_kwargs={"server_default": text("1")})
    page_size: int
    expected_total: int | None = None
    started_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    inventory_complete: bool = Field(
        default=False, sa_column_kwargs={"server_default": text("false")}
    )
    attempts: int = Field(default=0, sa_column_kwargs={"server_default": text("0")})
    # Publication history
    # Job 42 was admitted and published once, but its worker has not
    # started yet. dispatch_attempts=1 while attempts=0.
    dispatch_attempts: int = Field(
        default=0,
        sa_column_kwargs={"server_default": text("0")},
    )

    last_dispatch_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
    )
    # Latest Redis publication outcome, independent of worker execution.
    # None          → No recorded outcome, pending or interrupted publication.
    # "confirmed"   → Redis acknowledged the message.
    # "rejected"    → Redis explicitly refused publication.
    # "unconfirmed" → Delivery is uncertain, e.g. a network timeout.
    #
    # Job 42: attempt 1 times out → "unconfirmed".
    # Manual recovery starts attempt 2 → None → "confirmed".
    # Ignore delayed responses from earlier attempts.
    last_dispatch_outcome: str | None = Field(
        default=None,
        sa_type=Text,
    )
    # Manual recovery history
    # An accepted recovery at 10:05 increments recovery_attempts to 1.
    # With a 60-second cooldown, the next recovery is eligible at 10:06.
    recovery_attempts: int = Field(
        default=0,
        sa_column_kwargs={"server_default": text("0")},
    )

    last_recovery_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
    )
    # Cancellation history
    # Cancellation requested at 10:07 prevents new execution claims.
    # A running worker completes its current atomic operation first.
    cancellation_requested_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
    )
    # Job 42 stops safely at 10:07:03.
    # cancelled_at and finished_at receive the same timestamp.
    cancelled_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),
    )
    created_at: datetime = Field(sa_type=DateTime(timezone=True))
    finished_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))


class IngestionJobItem(SQLModel, table=True):
    __tablename__ = "ingestion_job_items"  # pyright: ignore[reportAssignmentType]

    # Each field describes a different aspect of an article's job outcome.
    # action:       Mirror operation performed during synchronization.
    # is_missing:   Article absent from a validated upstream inventory.
    # local_only:   Previously persisted work processed without contacting IOQS.
    # failed:       Whether the article has an unresolved processing failure.
    # failed_phase: Phase in which the unresolved failure occurred.
    #
    # Scenario                 action  is_missing  local_only  failed  failed_phase
    # Successfully inserted    INSERT  False       False       False   None
    # Missing upstream         None    True        False       False   None
    # Insertion failed         None    False       False       True    SYNCHRONIZE
    # Inserted, cleaning failed INSERT False       False       True    PREPARE
    # Updated, chunking failed UPDATE  False       False       True    CHUNK
    # Unchanged, embed failed  UNCHANGED False     False       True    EMBED
    # EMBED_ONLY succeeded     None    False       True        False   None
    # EMBED_ONLY failed        None    False       True        True    EMBED
    #
    # Preserve the original mirror action when a later phase fails.
    # A successful retry clears failed and failed_phase.
    # Missing articles require source_id and snapshot_ingested_at
    # to preserve their pre-deletion state.
    # Local-only items require source_id and never have a mirror action.
    __table_args__ = (
        CheckConstraint(
            """
            (
                local_only
                AND NOT is_missing
                AND source_id IS NOT NULL
                AND action IS NULL
            )
            OR
            (
                NOT local_only
                AND
                (
                    (
                        is_missing
                        AND source_id IS NOT NULL
                        AND snapshot_ingested_at IS NOT NULL
                        AND action IS NULL
                        AND NOT failed
                    )
                    OR
                    (
                        NOT is_missing
                        AND
                        (
                            (action IS NOT NULL AND source_id IS NOT NULL)
                            OR
                            (action IS NULL AND failed)
                        )
                    )
                )
            )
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

    # Job 43 found generation 73 under another registry ID. Keep this
    # historical ID even after replacement retires the original build.
    incompatible_generation_id: int | None = Field(default=None, sa_type=BigInteger)

    # Job 43 embeds article 17's stored chunks without contacting IOQS.
    # local_only=True, source_id=17 and action=None distinguish this
    # work from a synchronization observation or a missing article.
    local_only: bool = Field(
        default=False,
        nullable=False,
        sa_column_kwargs={"server_default": text("false")},
    )

    failed: bool = Field(
        default=False, sa_column_kwargs={"server_default": text("false")}
    )

    # Article 17 remains CHUNKED when embedding fails.
    # failed=True and failed_phase=EMBED identify the unresolved work.
    # A successful retry clears failed and sets failed_phase=None.
    failed_phase: IngestionPhase | None = Field(
        default=None,
        sa_type=INGESTION_PHASE,
        nullable=True,
    )
