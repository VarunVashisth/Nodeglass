from fastapi import APIRouter, Depends

from ...core.resources import ApplicationResources
from ..dependencies import resources

router = APIRouter(prefix="/api/projects/{project_id}")


@router.post("/scan", status_code=202)
def start_scan(project_id: str, app: ApplicationResources = Depends(resources)) -> dict:
    return app.scans.start(project_id)


@router.post("/cancel", status_code=202)
def cancel_scan(project_id: str, app: ApplicationResources = Depends(resources)) -> dict:
    return app.scans.cancel(project_id)


@router.get("/status")
def scan_status(project_id: str, app: ApplicationResources = Depends(resources)) -> dict:
    return app.scans.status(project_id)

