"""
The actual work a queued job does: run the LangGraph investigation and
write the result back to the incident's row in Postgres. This runs in the
RQ worker process (see worker.py), not in the FastAPI request/response
cycle — that's the whole point of the queue: POST /incidents returns
immediately with a queued incident_id, and the slow part
(LLM calls, Loki/Prometheus/git/k8s queries) happens in the background.
"""
from __future__ import annotations

import logging

from rq import get_current_job
from rq.job import Job

from app.db.models import Incident
from app.db.session import SessionLocal, engine
from app.graph.build_graph import build_graph

logger = logging.getLogger(__name__)


def record_failure(incident_id: str, error: str, job: Job | None) -> None:
    """Back to "queued" if RQ will retry the job, otherwise "failed"."""
    will_retry = bool(job and job.retries_left)
    db = SessionLocal()
    try:
        incident = db.query(Incident).filter(Incident.id == incident_id).first()
        # A finished report stays, even if a second run fails or the process dies after saving it.
        if incident is not None and incident.status != "done":
            incident.status = "queued" if will_retry else "failed"
            incident.error = error
            db.commit()
    finally:
        db.close()


def handle_killed_job(job: Job, *_details) -> None:
    """Called by the worker when the job's process died (e.g. out of memory), so no except block ran."""
    record_failure(job.args[0], "The worker process was killed during the investigation", job)
    engine.dispose()  # this runs in the parent process, see worker.py


def run_incident_investigation(incident_id: str) -> None:
    db = SessionLocal()
    try:
        incident = db.query(Incident).filter(Incident.id == incident_id).first()
        if incident is None:
            logger.error("Incident %s not found when job started", incident_id)
            return
        if incident.status == "done":
            # RQ can deliver a job again if the worker died before it reported success.
            logger.info("Incident %s is already done, skipping", incident_id)
            return

        incident.status = "running"
        db.commit()

        graph = build_graph()
        result = graph.invoke({"engineer_report": incident.engineer_report, "findings": []})

        incident.service = result.get("service")
        incident.severity = result.get("severity")
        incident.time_window_minutes = str(result.get("time_window_minutes"))
        incident.findings = result.get("findings")
        incident.root_cause = result.get("root_cause")
        incident.confidence = result.get("confidence")
        incident.recommendations = result.get("recommendations")
        incident.report = result.get("report")
        incident.error = None  # clear the error of an earlier attempt
        incident.status = "done"
        db.commit()

    except Exception as e:
        logger.exception("Incident %s investigation failed", incident_id)
        db.rollback()
        record_failure(incident_id, str(e), get_current_job())
        raise  # RQ only retries a job, or lists it as failed, if it sees the exception
    finally:
        db.close()

