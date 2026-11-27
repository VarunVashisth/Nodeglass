from fastapi import APIRouter, Depends, Query

from ...core.resources import ApplicationResources
from ...schemas.graphs import Graph
from ...services.graph_service import GraphRequest
from ..dependencies import resources

router = APIRouter(prefix="/api/projects/{project_id}")


@router.get("/functions/{symbol_id}/flow", response_model=Graph)
def function_flow(project_id: str, symbol_id: str, limit: int = Query(200, ge=1, le=500),
                  include_data: bool = False, include_calls: bool = False,
                  app: ApplicationResources = Depends(resources)) -> dict:
    return app.graphs.generate(project_id, GraphRequest(
        view="flow", start=symbol_id, limit=limit,
        include_data=include_data, include_calls=include_calls))

