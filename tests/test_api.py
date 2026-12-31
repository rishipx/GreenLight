from concurrent.futures import ThreadPoolExecutor

from greenlight.config import settings
from tests.conftest import ALERT


def test_alert_is_saved_first_and_diagnosed_after(client):
    created = client.post("/api/v1/incidents/ingest", json=ALERT).json()
    assert created["root_cause"] is None

    saved = client.get(f"/api/v1/incidents/{created['id']}").json()
    assert saved["remediation_key"] == "payment_gateway_restart"


def test_identical_alerts_at_once_create_one_incident(client):
    with ThreadPoolExecutor(5) as pool:
        replies = list(pool.map(lambda _: client.post("/api/v1/incidents/ingest", json=ALERT), range(5)))
    assert {reply.status_code for reply in replies} == {201}
    assert len({reply.json()["id"] for reply in replies}) == 1


def test_wrong_secret_is_refused(client, monkeypatch):
    monkeypatch.setattr(settings, "alertmanager_webhook_secret", "right")
    reply = client.post("/api/v1/webhooks/alertmanager", json={}, headers={"Authorization": "Bearer wrong"})
    assert reply.status_code == 401


def test_rate_limit_covers_all_paths(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_requests", 2)
    codes = [client.get(f"/api/v1/incidents/{i}").status_code for i in range(3)]
    assert codes == [404, 404, 429]


def test_oversized_chunked_body_is_refused(client, monkeypatch):
    monkeypatch.setattr(settings, "max_request_bytes", 100)
    chunks = (b"x" * 60 for _ in range(3))
    assert client.post("/api/v1/webhooks/alertmanager", content=chunks).status_code == 413
