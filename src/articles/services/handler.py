"""Translate validated IOQS article fields for ingestion."""

from dataclasses import dataclass

from src.articles.models.storage import SourceType
from src.articles.schemas.ioqs import IOQSArticle
from src.ingestion.schemas.resources import ResourceInput


@dataclass(frozen=True, slots=True)
class ArticleMetadata:
    seq: int | None
    series: int | None
    parent: int | None
    enabled: bool | None


type ArticleInput = ResourceInput[ArticleMetadata]


class ArticleHandler:
    def map_record(self, record: IOQSArticle) -> ArticleInput:
        # record.id=817 and record.name="مقال 817" become upstream_id and title.
        # Keep enabled=False independent of deletion and preserve html=None.
        return ResourceInput(
            source_type=SourceType.ARTICLE,
            upstream_id=record.id,
            title=record.name,
            html=record.description,
            created_at=record.created_at,
            updated_at=record.updated_at,
            deleted_at=record.deleted_at,
            metadata=ArticleMetadata(
                seq=record.seq,
                series=record.series,
                parent=record.parent,
                enabled=record.enabled,
            ),
        )
