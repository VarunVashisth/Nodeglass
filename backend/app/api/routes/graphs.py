from typing import Literal

from fastapi import APIRouter, Depends, Query

from ...core.resources import ApplicationResources
from ...schemas.graphs import Graph
from ...services.graph_service import GraphRequest
from ..dependencies import resources

router = APIRouter(prefix="/api/projects/{project_id}")


@router.get("/graph", response_model=Graph)
def graph(project_id: str, view: Literal["dependency", "calls", "flow"] = "dependency",
          start: str | None = None,
          direction: Literal["upstream", "downstream"] = "downstream",
          depth: int = Query(2, ge=0, le=10), limit: int = Query(200, ge=1, le=500),
          file_id: str | None = None, edge_types: str | None = None,
          include_data: bool = False, include_calls: bool = False,
          include_ownership: bool = True, group_calls: bool = True,
          app: ApplicationResources = Depends(resources)) -> dict:
    return app.graphs.generate(project_id, GraphRequest(
        view=view, start=start, direction=direction, depth=depth, limit=limit,
        file_id=file_id, edge_types=edge_types, include_data=include_data,
        include_calls=include_calls, include_ownership=include_ownership,
        group_calls=group_calls))

