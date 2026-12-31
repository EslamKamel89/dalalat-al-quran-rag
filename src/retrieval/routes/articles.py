"""Public, stateless article retrieval."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, FiniteFloat

from src.core.config.dependencies import SettingsDep
from src.core.persistence.dependencies import SessionFactoryDep
from src.embeddings.repositories.embeddings import EmbeddingConfiguration
from src.retrieval.services.context import retrieve_articles
from src.retrieval.services.search import MAX_QUESTION_CHARS, InvalidQuestion

router = APIRouter()


QuestionText = Annotated[str, Field(min_length=1, max_length=MAX_QUESTION_CHARS)]


class ArticleQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: QuestionText


class ArticleEvidence(BaseModel):
    rank: int
    score: FiniteFloat
    metric: Literal["cosine_similarity"] = "cosine_similarity"
    distance: FiniteFloat
    distance_metric: Literal["l2"] = "l2"
    # Read source_id=17 from shared evidence but keep article_id=17 on the wire.
    article_id: int = Field(validation_alias=AliasChoices("article_id", "source_id"))
    upstream_id: int
    title: str
    generation_id: int
    chunk_id: int
    chunk_index: int
    content: str = Field(validation_alias=AliasChoices("content", "chunk_text"))
    section: str | None
    start_offset: int | None
    end_offset: int | None
    token_count: int | None
    embedding: EmbeddingConfiguration
    retrieval_version: str
    chunk_url: str


@router.post("/retrieval/articles")
async def article_context(
    body: ArticleQuestion,
    response: Response,
    settings: SettingsDep,
    sessions: SessionFactoryDep,
) -> list[ArticleEvidence]:
    # The caller submits "ما الفرق بين منه وفيه؟". Only this route sets channel="api".
    response.headers["Cache-Control"] = "no-store"
    try:
        rows = await retrieve_articles(
            body.question,
            channel="api",
            settings=settings,
            sessions=sessions,
        )
        return [
            ArticleEvidence.model_validate(row, from_attributes=True) for row in rows
        ]
    except InvalidQuestion:
        raise HTTPException(422, "Invalid question") from None
    except Exception:
        raise HTTPException(503, "Article retrieval unavailable") from None
