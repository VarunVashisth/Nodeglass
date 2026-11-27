from fastapi import APIRouter, Depends

from ...core.resources import ApplicationResources
from ...schemas.projects import OpenProject, Project
from ...services.project_service import open_project
from ..dependencies import resources

router = APIRouter(prefix="/api/projects")


@router.post("/open", response_model=Project)
def open_repository(body: OpenProject, app: ApplicationResources = Depends(resources)) -> Project:
    return open_project(app.sessions, body)

