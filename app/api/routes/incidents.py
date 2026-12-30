from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.models import Incident
from app.db.session import get_db
from app.queue.connection import incident_queue
from app.queue.tasks import run_incident_investigation
from app.schemas.schemas import IncidentCreateRequest, IncidentDetailOut, IncidentSummaryOut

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
    incident_queue.enqueue(run_incident_investigation, incident.id, job_timeout=600)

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
