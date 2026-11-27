from sqlalchemy.orm import Session

from ..core.exceptions import ResourceNotFound
from ..db.models import Repository


def get_project(session: Session, project_id: str) -> Repository:
    project = session.get(Repository, project_id)
    if project is None:
        raise ResourceNotFound("Repository not found")
    return project

