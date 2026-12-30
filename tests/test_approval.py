from greenlight.db import SessionLocal
from greenlight.db.models import RemediationJob
from tests.conftest import click


def job_count():
    with SessionLocal() as db:
        return db.query(RemediationJob).count()


def test_approval_queues_exactly_one_job(client, prompt):
    assert click(client, prompt)["action"] == "QUEUED"
    assert click(client, prompt)["status"] == "conflict"
    assert job_count() == 1


def test_dismiss_queues_nothing(client, prompt):
    assert click(client, prompt, action="dsm")["action"] == "DISMISSED"
    assert job_count() == 0


def test_unknown_user_cannot_approve(client, prompt):
    assert click(client, prompt, user=999)["status"] == "forbidden"
    assert job_count() == 0


def test_wrong_token_is_refused(client, prompt):
    assert click(client, {**prompt, "token": "guess"})["status"] == "forbidden"
