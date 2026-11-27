from sqlalchemy.orm import sessionmaker

from ..repositories.projects import get_project
from ..repositories.source_files import list_project_files


def list_files(sessions: sessionmaker, project_id: str) -> list[dict]:
    with sessions() as session:
        get_project(session, project_id)
        return [
            {
                "id": item.id, "path": item.path, "language": item.language,
                "status": item.status, "errors": item.errors, "size": item.size,
            }
            for item in list_project_files(session, project_id)
        ]

