"""Runs approved runbooks: ``python -m greenlight.worker``. Synchronous and exposes no ports."""

import logging
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from greenlight.config import settings, setup_logging
from greenlight.db import SessionLocal, init_db
from greenlight.db.models import Incident, IncidentAudit, RemediationJob
from greenlight.runbooks import execute

logger = logging.getLogger(__name__)


def _audit(db: Session, job: RemediationJob, action: str, **details) -> None:
    db.add(
        IncidentAudit(
            incident_id=job.incident_id,
            actor_telegram_id=job.requested_by,
            action=action,
            details={"execution_id": job.id, **details},
        )
    )


def _finish(db: Session, job: RemediationJob, result: dict) -> None:
    now = datetime.now(UTC)
    succeeded = result["success"]
    job.status = "SUCCEEDED" if succeeded else "FAILED"
    job.result = result
    job.claimed_at = None
    job.completed_at = now
    incident = db.get(Incident, job.incident_id)
    incident.status = "EXECUTED" if succeeded else "FAILED"
    incident.execution_result = result
    incident.updated_at = now
    _audit(db, job, "EXECUTED" if succeeded else "EXECUTION_FAILED", result=result)


def claim_job(db: Session) -> RemediationJob | None:
    """Take the oldest queued job. SKIP LOCKED keeps two workers off the same row."""
    job = db.execute(
        select(RemediationJob)
        .where(RemediationJob.status == "QUEUED")
        .order_by(RemediationJob.created_at)
        .with_for_update(skip_locked=True)
        .limit(1)
    ).scalar_one_or_none()
    if job:
        job.status = "RUNNING"
        job.claimed_at = datetime.now(UTC)
        job.attempt_count += 1
        db.commit()
    return job


def recover_stale_jobs(db: Session) -> int:
    """Requeue jobs whose lease expired, or fail them once attempts run out."""
    cutoff = datetime.now(UTC) - timedelta(seconds=settings.worker_lease_seconds)
    stale = db.scalars(
        select(RemediationJob)
        .where(RemediationJob.status == "RUNNING", RemediationJob.claimed_at < cutoff)
        .with_for_update(skip_locked=True)
    ).all()

    for job in stale:
        if job.attempt_count < settings.worker_max_attempts:
            job.status = "QUEUED"
            job.claimed_at = None
            _audit(db, job, "JOB_REQUEUED", attempt_count=job.attempt_count)
            logger.warning("Job %s requeued", job.id)
        else:
            error = "Worker lease expired; max attempts exceeded"
            _finish(db, job, {"success": False, "exit_code": -1, "stdout": "", "stderr": error})
            logger.error("Job %s failed after %s attempts", job.id, job.attempt_count)

    if stale:
        db.commit()
    return len(stale)


def process_once() -> bool:
    """Process at most one job. Returns ``True`` if one was completed."""
    with SessionLocal() as db:
        try:
            recover_stale_jobs(db)
            job = claim_job(db)
            if not job:
                return False
            result = execute(job.remediation_key)
            _finish(db, job, result)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Job processing failed")
            return False
        logger.info("Job %s finished, success=%s", job.id, result["success"])
        return True


def run_forever() -> None:
    init_db()
    while True:
        if not process_once():
            time.sleep(settings.worker_poll_seconds)


def main() -> None:
    setup_logging()
    run_forever()


if __name__ == "__main__":
    main()
