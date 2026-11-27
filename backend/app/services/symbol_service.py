from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from ..core.exceptions import ResourceNotFound
from ..db.models import Entity, SourceFile
from ..repositories.entities import search_symbols
from ..repositories.projects import get_project
from .source_service import source_preview


def describe(entity: Entity) -> dict:
    return {
        "id": entity.id, "name": entity.name, "qualified_name": entity.qualified_name,
        "kind": entity.kind, "file_id": entity.file_id, "line": entity.line,
        "column": entity.column, "scope_id": entity.scope_id,
        "resolution": entity.resolution,
        "metadata": {k: v for k, v in entity.details.items() if k not in {"flow", "flow_version"}},
    }


def list_symbols(sessions: sessionmaker, project_id: str, q: str, file_id: str | None, limit: int) -> list[dict]:
    with sessions() as session:
        get_project(session, project_id)
        return [describe(item) for item in search_symbols(session, project_id, q, file_id, limit)
                if item.kind != "hook" or item.details.get("verified")]


def symbol_detail(sessions: sessionmaker, project_id: str, symbol_id: str) -> dict:
    with sessions() as session:
        session.connection().exec_driver_sql("BEGIN")
        repo = get_project(session, project_id)
        entity = session.get(Entity, symbol_id)
        if entity is None or entity.repository_id != project_id:
            raise ResourceNotFound("Symbol not found")
        source_file = session.get(SourceFile, entity.file_id)
        if source_file is None:
            raise ResourceNotFound("Source file not found")
        snippet, snippet_line, warning = source_preview(repo, source_file, entity)
        related = list(session.scalars(select(Entity).where(
            Entity.repository_id == project_id,
            (Entity.file_id == entity.file_id) | (Entity.target_id == symbol_id),
        )))
        related_by_id = {item.id: item for item in related}
        pending = {item.scope_id for item in related if item.scope_id} - related_by_id.keys()
        while pending:
            parents = list(session.scalars(select(Entity).where(
                Entity.repository_id == project_id, Entity.id.in_(pending))))
            related_by_id.update((parent.id, parent) for parent in parents)
            pending = {parent.scope_id for parent in parents if parent.scope_id} - related_by_id.keys()

        def belongs(item: Entity) -> bool:
            scope = item.scope_id
            while scope and scope != symbol_id:
                parent = related_by_id.get(scope)
                if not parent or parent.kind in {"function", "method", "class"}:
                    return False
                scope = parent.scope_id
            return scope == symbol_id

        def caller_info(item: Entity) -> dict:
            scope = related_by_id.get(item.scope_id)
            while scope and scope.kind not in {"function", "method"}:
                scope = related_by_id.get(scope.scope_id)
            return describe(item) | {"caller_id": scope.id if scope else None,
                                     "caller_name": scope.qualified_name if scope else "module"}

        return describe(entity) | {
            "file": source_file.path, "snippet": snippet, "snippet_line": snippet_line,
            "warning": warning,
            "callers": [caller_info(item) for item in related if item.kind == "call" and item.target_id == symbol_id],
            "callees": [describe(item) | {"target_id": item.target_id} for item in related if item.kind == "call" and belongs(item)],
            "references": [describe(item) for item in related if item.kind == "reference" and item.target_id == symbol_id],
        }
