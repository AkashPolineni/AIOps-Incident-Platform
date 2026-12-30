"""
The actual work a queued job does: run the LangGraph investigation and
write the result back to the incident's row in Postgres. This runs in the
RQ worker process (see worker.py), not in the FastAPI request/response
cycle — that's the whole point of the queue: POST /incidents returns
immediately with a queued incident_id, and the multi-minute investigation
(LLM calls, Loki/Prometheus/git/k8s queries) happens in the background.
"""
from __future__ import annotations

import logging

from app.db.models import Incident
from app.db.session import SessionLocal
from app.graph.build_graph import build_graph

logger = logging.getLogger(__name__)


def run_incident_investigation(incident_id: str) -> None:
    db = SessionLocal()
    try:
        incident = db.query(Incident).filter(Incident.id == incident_id).first()
        if incident is None:
            logger.error("Incident %s not found when job started", incident_id)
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
        incident.status = "done"
        db.commit()

    except Exception as e:
        logger.exception("Incident %s investigation failed", incident_id)
        db.rollback()
        incident = db.query(Incident).filter(Incident.id == incident_id).first()
        if incident is not None:
            incident.status = "failed"
            incident.error = str(e)
            db.commit()
    finally:
        db.close()
