from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

from greenlight.api.auth import require_secret
from greenlight.db import get_db
from greenlight.schemas import IncidentOut
from greenlight.services.alerts import alertmanager_reports
from greenlight.services.incidents import receive_alert

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])


@router.post(
    "/alertmanager",
    response_model=list[IncidentOut],
    status_code=201,
    dependencies=[Depends(require_secret("alertmanager_webhook_secret"))],
)
def alertmanager(payload: dict, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    return [receive_alert(report, "alertmanager", db, tasks) for report in alertmanager_reports(payload)]
