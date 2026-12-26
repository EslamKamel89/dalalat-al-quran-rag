"""Read one job, its model pin and resource-scoped inventory evidence."""

from dataclasses import dataclass

from sqlmodel import col
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel.sql.expression import Select

from src.articles.models.storage import SourceType
from src.ingestion.models.jobs import IngestionJob, IngestionJobStatus
from src.ingestion.repositories.dashboard_inventory import (
    JobInventory,
    read_job_inventory,
)
from src.ingestion.repositories.dashboard_processing import (
    ArticleProcessing,
    read_article_processing,
)
from src.ingestion.repositories.jobs import active_article_job_id
from src.embeddings.models.embeddings import EmbeddingModel


@dataclass(frozen=True, slots=True)
class PinnedModel:
    id: int
    provider: str
    model_name: str
    version: str
    dimensions: int
    configuration_key: str | None
    input_format_version: str | None
    encoding: str | None
    max_input_tokens: int | None


@dataclass(frozen=True, slots=True)
class JobDetail:
    job: IngestionJob
    model: PinnedModel | None
    inventory: JobInventory
    processing: ArticleProcessing | None
    blocking_job_id: int | None


async def read_job_detail(
    session: AsyncSession, job_id: int | None
) -> JobDetail | None:
    if job_id is None or not 0 < job_id < 2**63:
        return None
    # Job 42 keeps model #2 even after the default changes. A queued job
    # with embedding_model_id=None still returns a row with model=None.
    query = (
        Select[IngestionJob, EmbeddingModel | None](IngestionJob, EmbeddingModel)
        .outerjoin(
            EmbeddingModel, col(IngestionJob.embedding_model_id) == EmbeddingModel.id
        )
        .where(col(IngestionJob.id) == job_id)
    )
    row = (await session.exec(query)).one_or_none()
    if row is None:
        return None
    job, model = row
    inventory = await read_job_inventory(session, job)
    processing = None
    blocking_job_id = None
    if job.source_type == SourceType.ARTICLE:
        processing = await read_article_processing(
            session, job_id, job.embedding_model_id
        )
        # Failed job 42 stays on screen even when queued job 43 blocks replacement.
        if job.status == IngestionJobStatus.FAILED:
            blocking_job_id = await active_article_job_id(session)
    return JobDetail(job, pinned_model(model), inventory, processing, blocking_job_id)


def pinned_model(model: EmbeddingModel | None) -> PinnedModel | None:
    if model is None or model.id is None:
        return None
    # A legacy pin can have input_format_version="1" without an encoding
    # or token limit. Keep those unknown and omit unrelated JSON settings.
    config: dict[str, object] = (
        model.configuration if isinstance(model.configuration, dict) else {}
    )
    version = config.get("input_format_version")
    encoding = config.get("encoding")
    limit = config.get("max_input_tokens")
    return PinnedModel(
        id=model.id,
        provider=model.provider,
        model_name=model.model_name,
        version=model.version,
        dimensions=model.dimensions,
        configuration_key=model.configuration_key,
        input_format_version=version if isinstance(version, str) else None,
        encoding=encoding if isinstance(encoding, str) else None,
        max_input_tokens=limit if type(limit) is int and limit > 0 else None,
    )
