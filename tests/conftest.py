import os

# Set before greenlight is imported, so the settings pick these up.
os.environ.update(
    DATABASE_URL="sqlite:///./test.db",
    APP_ENV="development",
    TELEGRAM_ADMIN_IDS="1",
    TELEGRAM_BOT_TOKEN="",
    TELEGRAM_WEBHOOK_SECRET="",
    INGEST_API_KEY="",
    LLM_API_KEY="",
    REMEDIATION_MODE="dry-run",
    DEDUPE_WINDOW_SECONDS="300",
)

import pytest
from fastapi.testclient import TestClient

from greenlight.api import middleware
from greenlight.db import Base, engine
from greenlight.main import app
from greenlight.schemas import TriageDiagnosis
from greenlight.services import incidents, telegram

ALERT = {"service_name": "payments", "host_ip": "10.0.0.1", "error_trace": "too many clients already connected"}


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    """Empty database, fresh rate limit and a fake LLM for every test."""
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    middleware._hits.clear()
    diagnosis = TriageDiagnosis(
        root_cause="Connection pool exhausted",
        severity="P0",
        suggested_fix="Restart the worker",
        remediation_key="payment_gateway_restart",
        confidence_score=0.9,
    )
    monkeypatch.setattr(incidents, "analyze", lambda report: diagnosis)


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def prompt(client, monkeypatch):
    """Send one alert and capture the incident id and token Telegram would receive."""
    sent = {}
    monkeypatch.setattr(telegram, "send_prompt", lambda incident, token: sent.update(id=incident.id, token=token))
    client.post("/api/v1/incidents/ingest", json=ALERT)
    return sent


def click(client, prompt, action="exec", user=1):
    data = f"{action}:{prompt['id']}:{prompt['token']}"
    update = {"callback_query": {"id": "c1", "from": {"id": user}, "data": data}}
    return client.post("/api/v1/webhooks/telegram", json=update).json()
