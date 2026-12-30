"""Telegram Bot API client."""

import html
import logging

import httpx

from greenlight.config import settings
from greenlight.db.models import Incident

logger = logging.getLogger(__name__)


def _call(method: str, payload: dict) -> None:
    """No-op without a bot token. Errors never carry the URL, which contains the token."""
    if not settings.telegram_bot_token:
        return
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/{method}"
    try:
        response = httpx.post(url, json=payload, timeout=8)
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Telegram {method} failed: {type(exc).__name__}") from None
    if response.is_error:
        raise RuntimeError(f"Telegram {method} failed: HTTP {response.status_code}")


def _prompt(incident: Incident) -> str:
    footer = (
        f"Human approval required. Token expires in {settings.approval_ttl_seconds}s. Mode: {settings.remediation_mode}"
        if incident.remediation_key
        else "No automated remediation available. Manual investigation required."
    )
    return (
        f"<b>GREENLIGHT INCIDENT [{incident.severity}]</b>\n\n"
        f"<b>Service:</b> <code>{html.escape(incident.service_name)}</code>\n"
        f"<b>Host:</b> <code>{html.escape(incident.host_ip)}</code>\n\n"
        f"<b>Root cause</b>\n{html.escape(incident.root_cause or 'Pending')}\n\n"
        f"<b>Proposed runbook</b>\n<code>{html.escape(incident.remediation_key or 'none')}</code>\n\n"
        f"<i>{footer}</i>"
    )


def send_prompt(incident: Incident, token: str) -> None:
    """Ask every admin; the first valid click wins. One failed delivery does not block the others."""
    buttons = [{"text": "Dismiss", "callback_data": f"dsm:{incident.id}:{token}"}]
    if incident.remediation_key:
        buttons.insert(0, {"text": "Approve & Queue", "callback_data": f"exec:{incident.id}:{token}"})
    message = {"text": _prompt(incident), "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [buttons]}}

    for chat_id in sorted(settings.admin_ids):
        try:
            _call("sendMessage", {"chat_id": chat_id, **message})
        except Exception:
            logger.exception("Could not message admin %s about incident %s", chat_id, incident.id)


def ack(callback_id: str, text: str, alert: bool = False) -> None:
    """Never raises: a Telegram outage must not turn a committed decision into a 500."""
    try:
        _call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text, "show_alert": alert})
    except Exception:
        logger.exception("Could not answer the Telegram click")


def finalize(message: dict, badge: str) -> None:
    """Remove the buttons and append the outcome. Never raises."""
    chat_id = message.get("chat", {}).get("id")
    message_id = message.get("message_id")
    if not (chat_id and message_id):
        return
    # Telegram hands back plain text, so it must be escaped again for HTML mode.
    text = f"{html.escape(message.get('text', ''), quote=False)}\n\n<b>Status:</b> {badge}"
    try:
        _call(
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": text,
                "parse_mode": "HTML",
                "reply_markup": {"inline_keyboard": []},
            },
        )
    except Exception:
        logger.exception("Could not update the Telegram message")
