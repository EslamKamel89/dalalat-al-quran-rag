"""Explicit, authenticated article index maintenance."""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from src.articles.models.storage import SourceType
from src.articles.repositories.generations import reset_article_index
from src.core.persistence.dependencies import SessionFactoryDep
from src.ingestion.repositories.jobs import (
    IngestionBusyError,
    require_idle_inventory,
)

router = APIRouter()


class ResetConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation: Literal["RESET"]


class ResetResult(BaseModel):
    operation: Literal["chunks", "cleaned"]
    chunks: int
    embeddings: int


@router.post("/reset-chunks")
async def reset_article_chunks(
    payload: ResetConfirmation,
    session_factory: SessionFactoryDep,
) -> ResetResult:
    return await _reset_index(session_factory, "chunks")


@router.post("/reset-cleaned-html")
async def reset_cleaned_html(
    payload: ResetConfirmation,
    session_factory: SessionFactoryDep,
) -> ResetResult:
    return await _reset_index(session_factory, "cleaned")


async def _reset_index(
    session_factory: SessionFactoryDep,
    operation: Literal["chunks", "cleaned"],
) -> ResetResult:
    # 1. The route fixes the scope. The body can only confirm it.
    try:
        async with session_factory.begin() as session:
            # 2. Job 42 blocks both actions. New admissions wait for commit.
            await require_idle_inventory(session, SourceType.ARTICLE)
            # 3. Delete dependent rows and rewind milestones together.
            chunks, embeddings = await reset_article_index(
                session, clear_html=operation == "cleaned"
            )
    except IngestionBusyError as exc:
        raise HTTPException(409, "Article ingestion is active.") from exc
    return ResetResult(operation=operation, chunks=chunks, embeddings=embeddings)
