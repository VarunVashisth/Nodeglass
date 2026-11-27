from typing import Literal

from fastapi import APIRouter, Depends, Query

from ...core.resources import ApplicationResources
from ...schemas.graphs import Graph
from ...services.graph_service import GraphRequest
from ..dependencies import resources

router = APIRouter(prefix="/api/projects/{project_id}")


@router.get("/execution", response_model=Graph)
def execution(project_id: str, start: str,
              direction: Literal["upstream", "downstream"] = "downstream",
              depth: int = Query(2, ge=0, le=10), limit: int = Query(200, ge=1, le=500),
              app: ApplicationResources = Depends(resources)) -> dict:
    return app.graphs.generate(project_id, GraphRequest(
        view="calls", start=start, direction=direction, depth=depth,
        limit=limit, include_ownership=False))

