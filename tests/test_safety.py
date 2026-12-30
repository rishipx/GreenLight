import httpx
import pytest

from greenlight.config import settings
from greenlight.schemas import CrashReport
from greenlight.services import telegram, triage
from greenlight.services.redaction import redact_text
from tests.conftest import ALERT


def test_secrets_are_redacted():
    samples = [
        "DB_PASSWORD=hunter2",
        '{"password": "hunter2"}',
        "postgresql://app:hunter2@db:5432/prod",
        "Authorization: Bearer hunter2",
    ]
    for sample in samples:
        assert "hunter2" not in redact_text(sample)


def test_model_cannot_invent_a_command():
    diagnosis = triage.no_recommendation("test", "P1").model_copy(update={"remediation_key": "rm_rf"})
    assert triage.enforce_allowlist(diagnosis).remediation_key is None


def test_llm_failure_leaves_nothing_to_approve(monkeypatch):
    def unreachable(**_kwargs):
        raise ConnectionError

    monkeypatch.setattr(settings, "llm_api_key", "key")
    monkeypatch.setattr(triage, "OpenAI", unreachable)
    assert triage.analyze(CrashReport(**ALERT)).remediation_key is None


def test_telegram_errors_hide_the_bot_token(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "SECRET")
    monkeypatch.setattr(httpx, "post", lambda url, **_kwargs: httpx.Response(400))
    with pytest.raises(RuntimeError) as error:
        telegram._call("sendMessage", {})
    assert "SECRET" not in str(error.value)
