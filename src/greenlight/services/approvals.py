"""Who can approve, how a token is checked, and how a click becomes exactly one job."""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.orm import Session

from greenlight.config import settings
from greenlight.db.models import Incident, IncidentAudit, Operator, RemediationJob
from greenlight.runbooks import RUNBOOKS


class Rejected(Exception):
    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def authorized_operator(db: Session, telegram_id: int) -> Operator | None:
    """A stored row wins over ``TELEGRAM_ADMIN_IDS``, so disabling it in the database revokes access."""
    operator = db.get(Operator, telegram_id)
    if operator is None and telegram_id in settings.admin_ids:
        operator = Operator(telegram_id=telegram_id, role="ADMIN", enabled=True)
        db.add(operator)
        db.commit()
    if operator and operator.enabled and operator.role in {"ADMIN", "APPROVER"}:
        return operator
    return None


def seed_operators(db: Session) -> None:
    for telegram_id in settings.admin_ids:
        if not db.get(Operator, telegram_id):
            db.add(Operator(telegram_id=telegram_id, role="ADMIN", enabled=True))
    db.commit()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_approval_token() -> tuple[str, str, datetime]:
    """Return ``(token, hash, expiry)``. Only the hash is stored."""
    token = secrets.token_urlsafe(12)  # short: Telegram caps callback data at 64 bytes
    expires = datetime.now(UTC) + timedelta(seconds=settings.approval_ttl_seconds)
    return token, hash_token(token), expires


def as_utc(value: datetime) -> datetime:
    """SQLite drops the timezone, so add it back."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _check_token(incident: Incident, token: str) -> None:
    if not incident.approval_token_hash or not hmac.compare_digest(hash_token(token), incident.approval_token_hash):
        raise Rejected("forbidden", "Invalid approval token")
    expires = incident.approval_expires_at
    if not expires or as_utc(expires) < datetime.now(UTC):
        raise Rejected("expired", "Approval token expired")
    if incident.approval_used_at is not None:
        raise Rejected("conflict", "Approval token already used")


def _claim(db: Session, incident_id: str, status: str) -> None:
    """A conditional UPDATE, so only one of several concurrent callers can win."""
    now = datetime.now(UTC)
    claimed = db.execute(
        update(Incident)
        .where(Incident.id == incident_id, Incident.status == "PENDING", Incident.approval_used_at.is_(None))
        .values(status=status, approval_used_at=now, updated_at=now)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise Rejected("conflict", "Incident already resolved")


def _audit(db: Session, incident_id: str, operator_id: int, name: str, /, **details) -> None:
    db.add(
        IncidentAudit(
            incident_id=incident_id,
            actor_telegram_id=operator_id,
            action=name,
            details={"incident_id": incident_id, **details},
        )
    )


def decide(
    db: Session, *, incident_id: str, token: str, approve: bool, operator_id: int, callback_id: str
) -> RemediationJob | None:
    """Return the queued job, or ``None`` for a dismissal. Raises ``Rejected`` otherwise."""
    incident = db.get(Incident, incident_id)
    if not incident:
        raise Rejected("not_found", "Incident not found")
    _check_token(incident, token)

    key = incident.remediation_key
    if approve and key not in RUNBOOKS:
        _audit(db, incident_id, operator_id, "REJECTED", reason="no_allowlisted_remediation_key", requested_key=key)
        db.commit()
        raise Rejected("no_recommendation", "No allowlisted remediation is available")

    action = "APPROVED" if approve else "DISMISSED"
    _claim(db, incident_id, "EXECUTING" if approve else "DISMISSED")
    # Metadata only: never the token or the raw Telegram update.
    _audit(db, incident_id, operator_id, action, callback_id=callback_id, actor_telegram_id=operator_id, action=action)

    job = None
    if approve:
        job = RemediationJob(incident_id=incident_id, remediation_key=key, requested_by=operator_id)
        db.add(job)
    db.commit()
    return job
