from dataclasses import dataclass
from threading import Lock
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from ..core.exceptions import GraphBusy
from ..db.models import Entity, SourceFile
from ..repositories.projects import get_project
from ..repositories.source_files import project_files_query
from .graph_builder import build_graph

GraphView = Literal["dependency", "calls", "flow"]
Direction = Literal["upstream", "downstream"]


@dataclass(frozen=True, slots=True)
class GraphRequest:
    view: GraphView = "dependency"
    start: str | None = None
    direction: Direction = "downstream"
    depth: int = 2
    limit: int = 200
    file_id: str | None = None
    edge_types: str | None = None
    include_data: bool = False
    include_calls: bool = False
    include_ownership: bool = True
    group_calls: bool = True


class GraphService:
    def __init__(self, sessions: sessionmaker, builder=build_graph):
        self._sessions = sessions
        self._builder = builder
        self._lock = Lock()

    def generate(self, project_id: str, request: GraphRequest) -> dict:
        if not self._lock.acquire(blocking=False):
            raise GraphBusy("A graph is already being generated; retry shortly")
        try:
            with self._sessions() as session:
                session.connection().exec_driver_sql("BEGIN")
                get_project(session, project_id)
                file_query = project_files_query(project_id)
                overview = request.view == "dependency" and not (request.start or request.file_id)
                if overview:
                    file_query = file_query.limit(request.limit + 1)
                files = list(session.scalars(file_query))
                entity_query = select(Entity).where(Entity.repository_id == project_id)
                if request.view == "dependency":
                    entity_query = entity_query.where(Entity.kind == "import")
                    if overview:
                        entity_query = entity_query.where(Entity.file_id.in_([item.id for item in files]))
                elif request.view == "flow":
                    owner = session.get(Entity, request.start) if request.start else None
                    if owner and owner.repository_id == project_id:
                        targets = select(Entity.target_id).where(
                            Entity.repository_id == project_id,
                            Entity.file_id == owner.file_id,
                            Entity.target_id.is_not(None),
                        )
                        entity_query = entity_query.where(
                            (Entity.file_id == owner.file_id) | Entity.id.in_(targets))
                    else:
                        entity_query = entity_query.where(Entity.id == request.start)
                entities = list(session.scalars(entity_query.order_by(Entity.file_id, Entity.start_byte)))
                return self._builder(
                    files, entities, request.view, request.start, request.direction,
                    request.depth, request.limit, request.file_id,
                    set(request.edge_types.split(",")) if request.edge_types else None,
                    request.include_data, request.include_calls, request.include_ownership,
                    request.group_calls,
                )
        finally:
            self._lock.release()

