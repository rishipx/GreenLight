from datetime import UTC, datetime, timedelta

from greenlight import worker
from greenlight.config import settings
from greenlight.db import SessionLocal
from greenlight.db.models import Incident
from tests.conftest import click


def test_worker_runs_an_approved_job(client, prompt):
    click(client, prompt)
    assert worker.process_once()
    with SessionLocal() as db:
        assert db.get(Incident, prompt["id"]).status == "EXECUTED"


def test_crashed_job_is_retried_then_failed(client, prompt):
    click(client, prompt)
    long_ago = datetime.now(UTC) - timedelta(hours=1)

    with SessionLocal() as db:
        job = worker.claim_job(db)
        job.claimed_at = long_ago
        db.commit()
        worker.recover_stale_jobs(db)
        assert job.status == "QUEUED"

        job.status, job.claimed_at, job.attempt_count = "RUNNING", long_ago, settings.worker_max_attempts
        db.commit()
        worker.recover_stale_jobs(db)
        assert job.status == "FAILED"
