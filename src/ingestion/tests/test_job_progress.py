"""Job progress and eligibility are projections of saved evidence."""

from datetime import UTC, timedelta

import pytest

from src.articles.models.storage import SourceType
from src.core.config.settings import Settings
from src.ingestion.models.jobs import (
    IngestionJobStatus as Status,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.dashboard_detail import pinned_model
from src.ingestion.routes.dashboard_params import positive_id
from src.ingestion.services.ingestion import resolve_phases
from src.ingestion.services.job_actions import job_actions, recovery_eligibility
from src.ingestion.services.job_progress import job_progress
from src.ingestion.tests.storage.dashboard_examples import STAMP, article_job
from src.embeddings.models.embeddings import EmbeddingModel


def test_dashboard_ids_fit_postgresql_bigint() -> None:
    assert positive_id("00042") == 42
    assert positive_id(str(2**63 - 1)) == 2**63 - 1
    for invalid in ("", "0", "-1", "1.2", "4e2", str(2**63), "9" * 5000):
        assert positive_id(invalid) is None


@pytest.mark.parametrize("mode", list(IngestionMode))
@pytest.mark.parametrize("status", list(Status))
def test_phase_plan(mode: IngestionMode, status: Status) -> None:
    job = article_job(status)
    plan = resolve_phases(mode)
    job.mode = mode
    job.phase = plan[0] if status == Status.QUEUED else plan[-1]
    progress = job_progress(job)
    assert [p.phase for p in progress.phases] == list(IngestionPhase)
    assert [p.phase for p in progress.phases if p.state != "Not applicable"] == list(
        plan
    )
    states = [p.state for p in progress.phases if p.phase in plan]
    if status == Status.QUEUED:
        assert states == ["Pending"] * len(plan)
        assert progress.queue_wait == progress.refreshed_at - STAMP
    else:
        assert states[:-1] == ["Complete"] * (len(plan) - 1)
        assert (
            states[-1]
            == {
                Status.RUNNING: "Current",
                Status.COMPLETED: "Complete",
                Status.CANCELLED: "Cancelled",
                Status.FAILED: "Failed",
            }[status]
        )


def test_interrupted_plan_and_event_times() -> None:
    job = article_job(Status.FAILED)
    job.started_at = STAMP + timedelta(seconds=2)
    job.finished_at = STAMP + timedelta(seconds=10)
    job.last_dispatch_outcome = "private broker error"
    progress = job_progress(job)
    assert [p.state for p in progress.phases] == [
        "Complete",
        "Complete",
        "Failed",
        "Not reached",
    ]
    assert progress.elapsed == timedelta(
        seconds=8
    ) and progress.queue_wait == timedelta(seconds=2)
    assert progress.dispatch is None
    assert [label for _, label in progress.timeline] == [
        "Created",
        "Latest dispatch",
        "Execution started",
        "Finished",
    ]
    assert all(at.tzinfo == UTC for at, _ in progress.timeline)
    job.mode = IngestionMode.EMBED_ONLY
    job.finished_at = STAMP
    progress = job_progress(job)
    assert progress.elapsed is None and progress.phases[-1].state == "Unknown"


def test_cancelled_before_start() -> None:
    job = article_job(Status.QUEUED)
    job.status = Status.CANCELLED
    job.cancelled_at = job.finished_at = STAMP + timedelta(seconds=12)
    progress = job_progress(job)
    assert progress.queue_wait == timedelta(seconds=12) and progress.elapsed is None
    assert all(p.state == "Not started" for p in progress.phases)


def test_action_boundaries() -> None:
    settings = Settings.model_construct(
        ingestion_recovery_grace_seconds=17, ingestion_recovery_cooldown_seconds=29
    )
    job = article_job(Status.QUEUED)
    for seconds, reason in [(17, "grace"), (46, "cooldown")]:
        edge = STAMP + timedelta(seconds=seconds)
        before = recovery_eligibility(job, settings, edge - timedelta(microseconds=1))
        assert (
            not before.allowed
            and before.eligible_at == edge
            and reason in before.reason
        )
        assert recovery_eligibility(job, settings, edge).allowed
        job.last_recovery_at = edge
    job.cancellation_requested_at = STAMP
    assert not recovery_eligibility(job, settings, STAMP + timedelta(days=1)).allowed
    assert job_actions(job, None).cancel_blocked
    job.source_type = SourceType.TAG
    job.status = Status.FAILED
    assert job_actions(job, None).replace_blocked


def test_legacy_pin_exposes_only_known_scalar_settings() -> None:
    model = EmbeddingModel(
        id=8,
        provider="fixture",
        model_name="test",
        dimensions=3,
        version="1",
        configuration={
            "encoding": {"private": True},
            "max_input_tokens": True,
            "input_format_version": "1",
        },
    )
    pin = pinned_model(model)
    assert pin and pin.input_format_version == "1"
    assert (
        pin.encoding is None
        and pin.max_input_tokens is None
        and "private" not in repr(pin)
    )
