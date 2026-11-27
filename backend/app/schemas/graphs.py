from typing import Any

from pydantic import BaseModel


class GraphNode(BaseModel):
    id: str
    type: str
    label: str
    file: str
    metadata: dict[str, Any]


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    type: str
    resolution: str
    metadata: dict[str, Any]


class Graph(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    truncated: bool = False
    warning: str | None = None

