from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from greenlight.api.auth import require_secret
from greenlight.db import get_db
from greenlight.db.models import Incident
from greenlight.schemas import CrashReport, IncidentOut
from greenlight.services.incidents import receive_alert

router = APIRouter(prefix="/api/v1/incidents", tags=["incidents"])

_ingest_auth = [Depends(require_secret("ingest_api_key"))]
_read_auth = [Depends(require_secret("read_api_key"))]


@router.post("/ingest", response_model=IncidentOut, status_code=201, dependencies=_ingest_auth)
def ingest(report: CrashReport, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    return receive_alert(report, "api", db, tasks)


@router.get("", response_model=list[IncidentOut], dependencies=_read_auth)
def list_incidents(db: Session = Depends(get_db)):
    return db.query(Incident).order_by(Incident.created_at.desc()).limit(50).all()


@router.get("/{incident_id}", response_model=IncidentOut, dependencies=_read_auth)
def get_incident(incident_id: str, db: Session = Depends(get_db)):
    if incident := db.get(Incident, incident_id):
        return incident
    raise HTTPException(404, "Incident not found")
