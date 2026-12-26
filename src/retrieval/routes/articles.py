"""Public, stateless article retrieval."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from src.core.config.dependencies import SettingsDep
from src.core.persistence.dependencies import SessionFactoryDep
from src.retrieval.services.context import ArticleEvidence, retrieve_articles
from src.retrieval.services.search import InvalidQuestion, MAX_QUESTION_CHARS

router = APIRouter()


QuestionText = Annotated[str, Field(min_length=1, max_length=MAX_QUESTION_CHARS)]


class ArticleQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: QuestionText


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
        return await retrieve_articles(
            body.question,
            channel="api",
            settings=settings,
            sessions=sessions,
        )
    except InvalidQuestion:
        raise HTTPException(422, "Invalid question") from None
    except Exception:
        raise HTTPException(503, "Article retrieval unavailable") from None
