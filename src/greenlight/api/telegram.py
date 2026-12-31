"""Operator clicks arriving from Telegram. Answers 200 so Telegram does not retry a refused click."""

import logging

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from greenlight.api.auth import verify_telegram_secret
from greenlight.db import get_db
from greenlight.services import telegram
from greenlight.services.approvals import Rejected, authorized_operator, decide

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/webhooks", tags=["telegram"])


def _reject(callback_id: str, actor: int, status: str, message: str) -> dict:
    logger.warning("Refused click from %s: %s", actor, status)
    telegram.ack(callback_id, message, alert=True)
    return {"status": status}


@router.post("/telegram", dependencies=[Depends(verify_telegram_secret)])
def telegram_webhook(update: dict, db: Session = Depends(get_db)):
    callback = update.get("callback_query")
    if not callback:
        return {"status": "ignored"}

    callback_id = callback.get("id", "")
    try:
        actor = int((callback.get("from") or {}).get("id", 0))
    except (TypeError, ValueError):
        actor = 0
    if not authorized_operator(db, actor):
        return _reject(callback_id, actor, "forbidden", "Unauthorized operator")

    parts = callback.get("data", "").split(":", 2)
    if len(parts) != 3 or parts[0] not in {"exec", "dsm"}:
        return _reject(callback_id, actor, "bad_request", "Malformed or unknown action")
    action, incident_id, token = parts

    try:
        job = decide(
            db,
            incident_id=incident_id,
            token=token,
            approve=action == "exec",
            operator_id=actor,
            callback_id=callback_id,
        )
    except Rejected as exc:
        return _reject(callback_id, actor, exc.status, exc.message)

    message = callback.get("message") or {}
    result = {"status": "success", "incident_id": incident_id}
    if job is None:
        telegram.ack(callback_id, "Incident dismissed")
        telegram.finalize(message, "DISMISSED")
        return {**result, "action": "DISMISSED"}

    telegram.ack(callback_id, "Approved. Remediation queued.")
    telegram.finalize(message, "QUEUED FOR REMEDIATION")
    logger.info("Incident %s approved by %s", incident_id, actor)
    return {**result, "action": "QUEUED", "execution_id": job.id}
