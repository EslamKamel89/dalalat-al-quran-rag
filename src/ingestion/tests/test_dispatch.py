from unittest.mock import patch

import pytest
from dramatiq.errors import BrokerError
from fastapi.testclient import TestClient
from pydantic import SecretStr
from redis.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NoPermissionError,
    RedisError,
    TimeoutError,
)

from src.core.config.settings import Settings


@pytest.mark.parametrize(
    "error, outcome",
    [
        (AuthenticationError, "rejected"),
        (AuthorizationError, "rejected"),
        (NoPermissionError, "rejected"),
        (TimeoutError, "unconfirmed"),
        (RedisError, "unconfirmed"),
        (BrokerError, "unconfirmed"),
    ],
)
def test_dispatch_failure_response(error, outcome):
    from src.main import create_app

    settings = Settings(_env_file=None, authorization_secret=SecretStr("test-only"))
    # Simulate the committed ID and the broker boundary. Exercise the real
    # dispatcher and HTTP handler between them without opening a connection.
    with (
        patch("src.main.get_settings", return_value=settings),
        patch(
            "src.ingestion.services.publication.start_ingestion_job", return_value=42
        ) as admit,
        patch("src.ingestion.services.publication.record_dispatch_outcome") as record,
        patch("src.ingestion.services.dispatch.get_ingestion_broker") as factory,
        patch("src.ingestion.services.dispatch.pr") as diagnostic,
        TestClient(create_app(), follow_redirects=False) as client,
    ):
        enqueue = factory.return_value.enqueue
        enqueue.side_effect = error("private broker detail")
        response = client.post(
            "/ingestion/articles",
            headers={"Authorization": "test-only"},
            json={"mode": "sync_only"},
        )

    # A timeout may follow delivery. Report job 42 without a second publish.
    admit.assert_awaited_once()
    record.assert_awaited_once_with(
        admit.await_args.args[0],
        job_id=42,
        dispatch_attempt=1,
        outcome=outcome,
    )
    enqueue.assert_called_once()
    assert enqueue.call_args.args[0].args == (42,)
    assert diagnostic.call_args.args[0]["status"] == f"publication_{outcome}"
    assert "private broker detail" not in str(diagnostic.call_args_list)
    assert response.status_code == 503
    assert response.json()["detail"]["job_id"] == 42
    assert response.json()["detail"]["dispatch_outcome"] == outcome
    assert "private broker detail" not in response.text


def test_recovery_request_guards():
    from src.main import create_app

    settings = Settings(_env_file=None, authorization_secret=SecretStr("test-only"))
    path = "/ingestion/articles/jobs/42/recover"
    with (
        patch("src.main.get_settings", return_value=settings),
        patch(
            "src.ingestion.routes.articles.reserve_article_recovery", return_value=None
        ) as reserve,
        patch("src.ingestion.routes.articles.publish_article_job") as publish,
        TestClient(create_app(), follow_redirects=False) as client,
    ):
        # Unauthorized requests and mode overrides cannot consume job 42's cooldown.
        assert client.post(path).status_code == 401
        client.headers["Authorization"] = "test-only"
        assert client.post(path, json={"mode": "full"}).status_code == 422
        assert client.post(path, params={"mode": "full"}).status_code == 422
        reserve.assert_not_awaited()
        assert client.post(path).status_code == 409
        reserve.assert_awaited_once_with(
            client.app_state["session_factory"],
            settings=settings,
            job_id=42,
        )
        publish.assert_not_awaited()


@pytest.mark.parametrize("outcome", ["confirmed", "rejected", "unconfirmed"])
@pytest.mark.parametrize("failure", ["database", "network"])
def test_dispatch_commit_failure(outcome, failure):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from sqlalchemy.exc import SQLAlchemyError

    from src.core.persistence.dependencies import get_session_factory
    from src.ingestion.services.dispatch import (
        ArticleDispatchError,
        ArticleDispatchRejectedError,
    )
    from src.main import create_app

    settings = Settings(_env_file=None, authorization_secret=SecretStr("test-only"))
    factory = MagicMock()
    # Job 42 received its broker result, but the transaction fails on exit.
    error = SQLAlchemyError if failure == "database" else OSError
    transaction = factory.begin.return_value
    transaction.__aexit__.side_effect = error("private database detail")
    job = SimpleNamespace(dispatch_attempts=1, last_dispatch_outcome=None)
    with (
        patch("src.main.get_settings", return_value=settings),
        patch(
            "src.ingestion.services.publication.start_ingestion_job", return_value=42
        ),
        patch(
            "src.ingestion.services.publication.dispatch_article_ingestion"
        ) as publish,
        patch("src.ingestion.services.delivery.get_article_job", return_value=job),
        patch("src.ingestion.services.delivery.pr") as service_log,
        patch("src.ingestion.services.publication.pr") as publication_log,
    ):
        app = create_app()
        app.dependency_overrides[get_session_factory] = lambda: factory
        if outcome == "rejected":
            publish.side_effect = ArticleDispatchRejectedError()
        elif outcome == "unconfirmed":
            publish.side_effect = ArticleDispatchError()
        with TestClient(app) as client:
            response = client.post(
                "/ingestion/articles",
                headers={"Authorization": "test-only"},
                json={"mode": "sync_only"},
            )

    publish.assert_awaited_once_with(42)
    transaction.__aexit__.assert_awaited_once()
    assert job.last_dispatch_outcome == outcome
    service_log.assert_not_called()
    diagnostic = publication_log.call_args_list[0].args[0]
    assert diagnostic["status"] == "dispatch_outcome_persistence_failed"
    assert diagnostic["job_id"] == 42 and diagnostic["outcome"] == outcome
    assert "private database detail" not in response.text + str(
        publication_log.call_args_list
    )
    if outcome == "confirmed":
        assert response.status_code == 202 and response.json() == {"job_id": 42}
    else:
        assert response.status_code == 503
        assert response.json()["detail"]["job_id"] == 42
        assert response.json()["detail"]["dispatch_outcome"] == outcome


def test_article_message_contract():
    import asyncio

    from src.ingestion.services import dispatch

    with patch.object(dispatch, "get_ingestion_broker") as factory:
        for invalid in (0, -1):
            with pytest.raises(ValueError):
                asyncio.run(dispatch.dispatch_article_ingestion(invalid))
        factory.assert_not_called()
        asyncio.run(dispatch.dispatch_article_ingestion(42))
        enqueue = factory.return_value.enqueue
        enqueue.assert_called_once()
        (message,) = enqueue.call_args.args
        assert message.queue_name == "ingestion"
        assert message.actor_name == "ingest_article"
        assert message.args == (42,)
        assert message.kwargs == {} and message.options == {}
