from pydantic import BaseModel, ConfigDict, Field

from src.ingestion.models.jobs import IngestionJobStatus, IngestionMode


class ArticleIngestionRequest(BaseModel):
    """Select the ingestion passes for a new article job."""

    # {"modes": "sync_only"} is rejected instead of silently
    # ignoring the misspelled field and starting a full job.
    model_config = ConfigDict(extra="forbid")
    # mode is required
    mode: IngestionMode = Field(..., description="Article ingestion mode.")


class ArticleIngestionAccepted(BaseModel):
    """Identify the durable job accepted for background execution."""

    # A committed job with ID 42 produces {"job_id": 42}.
    job_id: int = Field(
        gt=0,
        description="Persistent ingestion job identifier.",
    )


class ArticleCancellationAccepted(BaseModel):
    """Report the job status after accepting cancellation."""

    job_id: int = Field(
        gt=0,
        description="Persistent ingestion job identifier.",
    )

    # QUEUED job 42 becomes CANCELLED immediately.
    # RUNNING job 43 remains RUNNING while cancellation is pending.
    status: IngestionJobStatus = Field(
        description="Committed job status after the cancellation request.",
    )
