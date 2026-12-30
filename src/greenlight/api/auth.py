"""Who may call each endpoint."""

import hmac

from fastapi import HTTPException, Request

from greenlight.config import settings


def secrets_match(supplied: str, expected: str) -> bool:
    # Bytes, because comparing non-ASCII str raises TypeError.
    return hmac.compare_digest(supplied.encode(), expected.encode())


def require_secret(setting: str, header: str = "X-GreenLight-API-Key"):
    """Route dependency: the caller must send ``settings.<setting>`` in ``header`` or as a Bearer token.

    An unset secret leaves the route open in development and closed (503) in production.
    """

    def dependency(request: Request) -> None:
        expected = getattr(settings, setting)
        if not expected:
            if settings.is_production:
                raise HTTPException(503, f"{setting.upper()} is not configured")
            return
        scheme, _, bearer = request.headers.get("Authorization", "").partition(" ")
        supplied = request.headers.get(header) or (bearer.strip() if scheme.lower() == "bearer" else "")
        if not secrets_match(supplied, expected):
            raise HTTPException(401, "Invalid credentials")

    return dependency


def verify_telegram_secret(request: Request) -> None:
    expected = settings.telegram_webhook_secret
    if not expected:
        if settings.is_production:
            raise HTTPException(503, "TELEGRAM_WEBHOOK_SECRET is not configured")
        return
    if not secrets_match(request.headers.get("X-Telegram-Bot-Api-Secret-Token", ""), expected):
        raise HTTPException(403, "Invalid webhook secret")
