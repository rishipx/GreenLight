"""Save an alert right away, then diagnose it after the response has been sent."""

import hashlib
import logging
from datetime import UTC, datetime, timedelta

from fastapi import BackgroundTasks
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from greenlight.config import settings
from greenlight.db import SessionLocal
from greenlight.db.models import Incident
from greenlight.schemas import CrashReport
from greenlight.services import telegram
from greenlight.services.approvals import as_utc, issue_approval_token
from greenlight.services.triage import analyze

logger = logging.getLogger(__name__)


def receive_alert(report: CrashReport, source: str, db: Session, tasks: BackgroundTasks) -> Incident:
    """Return the matching open incident, or create one and schedule its triage."""
    key = _dedupe_key(report)
    if key:
        existing = db.query(Incident).filter_by(dedupe_key=key).first()
        if existing and _is_open(existing):
            return existing
        if existing:  # too old to reuse, so free the key
            existing.dedupe_key = None
            db.commit()

    incident = Incident(
        service_name=report.service_name,
        host_ip=report.host_ip,
        severity=report.severity.value,
        error_trace=report.error_trace,
        source=source,
        dedupe_key=key,
    )
    db.add(incident)
    try:
        db.commit()
    except IntegrityError:  # an identical alert was saved a moment ago
        db.rollback()
        return db.query(Incident).filter_by(dedupe_key=key).one()

    tasks.add_task(triage_incident, incident.id)
    return incident


def triage_incident(incident_id: str) -> None:
    """Ask the LLM, store the diagnosis and message the operators."""
    with SessionLocal() as db:
        incident = db.get(Incident, incident_id)
        diagnosis = analyze(
            CrashReport(
                service_name=incident.service_name,
                host_ip=incident.host_ip,
                severity=incident.severity,
                error_trace=incident.error_trace,
            )
        )
        token, token_hash, expires = issue_approval_token()
        incident.severity = diagnosis.severity.value
        incident.root_cause = diagnosis.root_cause
        incident.suggested_fix = diagnosis.suggested_fix
        incident.remediation_key = diagnosis.remediation_key
        incident.confidence_score = diagnosis.confidence_score
        incident.approval_token_hash = token_hash
        incident.approval_expires_at = expires
        db.commit()
        telegram.send_prompt(incident, token)
        logger.info("Incident %s triaged", incident_id)


def _dedupe_key(report: CrashReport) -> str | None:
    """Identical service, host and log give the same key. A window of 0 turns this off."""
    if settings.dedupe_window_seconds <= 0:
        return None
    text = "\n".join([report.service_name, report.host_ip, report.error_trace])
    return hashlib.sha256(text.encode()).hexdigest()


def _is_open(incident: Incident) -> bool:
    now = datetime.now(UTC)
    window = timedelta(seconds=settings.dedupe_window_seconds)
    expires = incident.approval_expires_at
    return (
        incident.status == "PENDING"
        and as_utc(incident.created_at) > now - window
        and (expires is None or as_utc(expires) > now)
    )
