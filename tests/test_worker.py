"""What happens to the incident row when an investigation or the queue fails."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base, Incident
from app.db.session import get_db
from app.main import app
from app.queue import tasks


@pytest.fixture
def sessions():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    make_session = sessionmaker(bind=engine)
    with patch.object(tasks, "SessionLocal", make_session):
        yield make_session


@pytest.fixture
def incident_id(sessions):
    with sessions() as db:
        incident = Incident(engineer_report="checkout is slow", status="queued")
        db.add(incident)
        db.commit()
        return incident.id


@pytest.fixture
def client(sessions):
    app.dependency_overrides[get_db] = lambda: sessions()
    yield TestClient(app)
    app.dependency_overrides.clear()


def load(sessions, incident_id):
    with sessions() as db:
        return db.get(Incident, incident_id)


@pytest.mark.parametrize("retries_left, status", [(1, "queued"), (0, "failed"), (None, "failed")])
def test_failure_is_recorded_and_reraised(sessions, incident_id, retries_left, status):
    with (
        patch.object(tasks, "build_graph", side_effect=RuntimeError("ollama down")),
        patch.object(tasks, "get_current_job", return_value=SimpleNamespace(retries_left=retries_left)),
        pytest.raises(RuntimeError),
    ):
        tasks.run_incident_investigation(incident_id)
    incident = load(sessions, incident_id)
    assert (incident.status, incident.error) == (status, "ollama down")


def test_success_after_a_retry_clears_the_old_error(sessions, incident_id):
    tasks.record_failure(incident_id, "ollama down", None)
    graph = SimpleNamespace(invoke=lambda state: {"service": "checkout", "findings": []})
    with patch.object(tasks, "build_graph", return_value=graph):
        tasks.run_incident_investigation(incident_id)
    incident = load(sessions, incident_id)
    assert (incident.status, incident.error) == ("done", None)


def test_killed_worker_process_does_not_leave_the_incident_running(sessions, incident_id):
    job = SimpleNamespace(args=(incident_id,), retries_left=0)
    tasks.handle_killed_job(job, 123, 9, None)
    assert load(sessions, incident_id).status == "failed"


def test_a_second_run_does_not_touch_a_finished_incident(sessions, incident_id):
    graph = SimpleNamespace(invoke=lambda state: {"service": "checkout", "findings": []})
    with patch.object(tasks, "build_graph", return_value=graph):
        tasks.run_incident_investigation(incident_id)
    with patch.object(tasks, "build_graph", side_effect=AssertionError("should not run again")):
        tasks.run_incident_investigation(incident_id)
    tasks.handle_killed_job(SimpleNamespace(args=(incident_id,), retries_left=0), 123, 9, None)
    incident = load(sessions, incident_id)
    assert (incident.status, incident.error) == ("done", None)


def test_api_reports_an_unreachable_queue(client, sessions):
    with patch("app.api.routes.incidents.incident_queue.enqueue", side_effect=RedisConnectionError("refused")):
        response = client.post("/api/v1/incidents", json={"engineer_report": "checkout is slow"})
    assert response.status_code == 503
    with sessions() as db:
        assert db.query(Incident).one().status == "failed"


@pytest.mark.parametrize("report", ["", "  \n", "\x00", "x" * 5001])
def test_api_rejects_empty_or_huge_reports(client, report):
    assert client.post("/api/v1/incidents", json={"engineer_report": report}).status_code == 422


def test_api_drops_characters_postgres_cannot_store(client):
    # Sent as raw JSON escapes, because a lone surrogate can't be encoded any other way.
    body = r'{"engineer_report": "pasted\u0000 log \ud800line"}'
    with patch("app.api.routes.incidents.incident_queue.enqueue"):
        response = client.post("/api/v1/incidents", content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 200
    assert response.json()["engineer_report"] == "pasted log line"


@pytest.mark.parametrize("origin, allowed", [("http://localhost:3001", True), ("https://evil.example", False)])
def test_cors_only_allows_configured_origins(client, origin, allowed):
    response = client.get("/api/v1/health", headers={"Origin": origin})
    assert ("access-control-allow-origin" in response.headers) is allowed
