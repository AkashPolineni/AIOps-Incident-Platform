from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from redis.exceptions import RedisError
from rq import Retry
from sqlalchemy.orm import Session

from app.db.models import Incident
from app.db.session import get_db
from app.queue.connection import incident_queue
from app.queue.tasks import run_incident_investigation
from app.schemas.schemas import IncidentCreateRequest, IncidentDetailOut, IncidentSummaryOut

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.post("", response_model=IncidentSummaryOut)
def create_incident(req: IncidentCreateRequest, db: Session = Depends(get_db)):
    incident = Incident(engineer_report=req.engineer_report, status="queued")
    db.add(incident)
    db.commit()
    db.refresh(incident)

    # Enqueue the actual investigation to run in the RQ worker process —
    # this request returns immediately rather than blocking for however
    # long the LLM calls and tool queries take.
    # Retries cover short outages, such as Ollama still starting up.
    try:
        incident_queue.enqueue(
            run_incident_investigation, incident.id, job_timeout=600, retry=Retry(max=2, interval=[10, 60])
        )
    except RedisError as e:
        # Without this the incident would stay "queued" forever.
        logger.exception("Could not queue incident %s", incident.id)
        incident.status = "failed"
        incident.error = "Could not reach the job queue"
        db.commit()
        raise HTTPException(status_code=503, detail="Job queue unavailable, try again later") from e

    return incident


@router.get("", response_model=list[IncidentSummaryOut])
def list_incidents(db: Session = Depends(get_db)):
    return db.query(Incident).order_by(Incident.created_at.desc()).all()


@router.get("/{incident_id}", response_model=IncidentDetailOut)
def get_incident(incident_id: str, db: Session = Depends(get_db)):
    incident = db.query(Incident).filter(Incident.id == incident_id).first()
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident
