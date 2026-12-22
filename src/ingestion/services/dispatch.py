import asyncio
from functools import lru_cache
from time import perf_counter

from dramatiq import Message
from dramatiq.brokers.redis import RedisBroker
from dramatiq.errors import BrokerError
from redis.backoff import NoBackoff
from redis.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NoPermissionError,
    RedisError,
)
from redis.retry import Retry

from src.core.config.settings import get_settings
from src.core.diagnostics.debug import pr

# The queue determines where the message goes. The actor name determines which function executes it.
# All ingestion actors consume messages from the same queue.
INGESTION_QUEUE_NAME = "ingestion"
# Actor names identify the resource-specific execution handler.
ARTICLE_ACTOR_NAME = "ingest_article"


class ArticleDispatchError(RuntimeError):
    """The article job could not be confirmed as dispatched."""


class ArticleDispatchRejectedError(ArticleDispatchError):
    """Redis explicitly rejected the publication request."""


@lru_cache(maxsize=1)
def get_ingestion_broker() -> RedisBroker:
    """Share one cached Redis broker across ingestion actors in this process."""
    settings = get_settings()

    # The API and worker share the Compose network, where the redis service
    # always listens at redis:6379. Only the timeouts need configuration.
    broker = RedisBroker(
        host="redis",
        port=6379,
        namespace="dalalat",
        socket_connect_timeout=settings.redis_connect_timeout_seconds,
        socket_timeout=settings.redis_socket_timeout_seconds,
        # A timeout publishing job 42 can leave delivery uncertain.
        # Let job recovery decide whether to retry the same ID.
        retry=Retry(NoBackoff(), 0),
    )
    pr({"status": "broker_configured"}, "IngestionDispatch.get_ingestion_broker")
    return broker


async def dispatch_article_ingestion(job_id: int) -> None:
    """Publish a committed article job ID through Dramatiq."""

    title = "ArticleDispatch.dispatch_article_ingestion"
    started_at = perf_counter()

    # 1. Reject invalid identifiers before contacting Redis.
    # PostgreSQL assigned job_id=42 during admission.
    if job_id <= 0:
        raise ValueError("Expected a positive ingestion job ID")

    # 2. Reuse the cached broker for this application process.
    broker = get_ingestion_broker()
    # 3. Job 42 becomes a message for ingest_article(42).
    # PostgreSQL retains the mode, phase and recovery checkpoints.
    message = Message(
        queue_name=INGESTION_QUEUE_NAME,
        actor_name=ARTICLE_ACTOR_NAME,
        args=(job_id,),
        kwargs={},
        options={},
    )
    try:
        # 4. Redis publication is synchronous.
        # Move it off the FastAPI event loop while awaiting confirmation.
        published = await asyncio.to_thread(
            broker.enqueue,
            message,
        )
    except (
        AuthenticationError,
        AuthorizationError,
        NoPermissionError,
    ) as exc:
        # Redis rejected this publication attempt for job 42.
        # Preserve its durable identity for recovery after configuration repair.
        pr(
            {
                "status": "publication_rejected",
                "job_id": job_id,
                "error_type": type(exc).__name__,
                "duration_seconds": round(perf_counter() - started_at, 2),
            },
            title,
        )

        raise ArticleDispatchRejectedError(
            "Article ingestion publication was rejected"
        ) from exc
    except (RedisError, BrokerError) as exc:
        # 5. A timeout may occur after Redis received job 42.
        # Preserve the committed job for delivery reconciliation.
        pr(
            {
                "status": "publication_unconfirmed",
                "job_id": job_id,
                "error_type": type(exc).__name__,
                "duration_seconds": round(perf_counter() - started_at, 2),
            },
            title,
        )
        raise ArticleDispatchError(
            "Article ingestion publication could not be confirmed"
        ) from exc

    # 6. Redis accepted the message for job 42.
    # The worker may still be waiting to begin execution.
    pr(
        {
            "status": "published",
            "job_id": job_id,
            "message_id": published.message_id,
            "queue": published.queue_name,
            "actor": published.actor_name,
            "duration_seconds": round(perf_counter() - started_at, 2),
        },
        title,
    )
