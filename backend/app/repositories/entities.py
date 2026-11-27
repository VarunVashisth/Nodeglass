from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Entity

VISIBLE_SYMBOL_KINDS = ("function", "method", "class", "variable", "parameter", "hook")


def search_symbols(
    session: Session, project_id: str, query_text: str, file_id: str | None, limit: int
) -> list[Entity]:
    query = select(Entity).where(
        Entity.repository_id == project_id, Entity.kind.in_(VISIBLE_SYMBOL_KINDS)
    )
    if query_text:
        query = query.where(Entity.name.contains(query_text, autoescape=True))
    if file_id:
        query = query.where(Entity.file_id == file_id)
    return list(session.scalars(query.order_by(Entity.file_id, Entity.start_byte).limit(limit)))

