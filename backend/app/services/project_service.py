from pathlib import Path

from sqlalchemy.orm import sessionmaker

from ..core.exceptions import InvalidRepository
from ..db.models import Repository
from .extractor import stable
from ..repositories.projects import get_project
from ..schemas.projects import OpenProject, Project


def open_project(sessions: sessionmaker, body: OpenProject) -> Project:
    try:
        root = Path(body.path).expanduser().resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Select a directory")
        next(root.iterdir(), None)
    except (OSError, ValueError) as exc:
        raise InvalidRepository(f"Cannot open repository: {exc}") from exc
    with sessions.begin() as session:
        key = stable(str(root))
        item = session.get(Repository, key)
        if item is None:
            item = Repository(id=key, path=str(root), name=root.name)
            session.add(item)
        return Project(id=item.id, path=item.path, name=item.name)


def require_project(sessions: sessionmaker, project_id: str) -> None:
    with sessions() as session:
        get_project(session, project_id)
