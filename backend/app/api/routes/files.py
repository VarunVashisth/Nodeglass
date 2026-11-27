from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from ...core.resources import ApplicationResources
from ...services.file_service import list_files
from ..dependencies import resources

router = APIRouter(prefix="/api/projects/{project_id}")


@router.get("/files")
def files(project_id: str, app: ApplicationResources = Depends(resources)) -> JSONResponse:
    return JSONResponse(list_files(app.sessions, project_id))

