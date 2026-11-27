from fastapi import APIRouter, Depends, Query

from ...core.resources import ApplicationResources
from ...services.symbol_service import list_symbols, symbol_detail
from ..dependencies import resources

router = APIRouter(prefix="/api/projects/{project_id}/symbols")


@router.get("")
def symbols(project_id: str, q: str = Query("", max_length=200), file_id: str | None = None,
            limit: int = Query(500, ge=1, le=2000),
            app: ApplicationResources = Depends(resources)) -> list[dict]:
    return list_symbols(app.sessions, project_id, q, file_id, limit)


@router.get("/{symbol_id}")
def symbol(project_id: str, symbol_id: str,
           app: ApplicationResources = Depends(resources)) -> dict:
    return symbol_detail(app.sessions, project_id, symbol_id)

