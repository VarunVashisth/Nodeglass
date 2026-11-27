from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from ..db.models import SourceFile


def project_files_query(project_id: str) -> Select[tuple[SourceFile]]:
    return select(SourceFile).where(SourceFile.repository_id == project_id).order_by(SourceFile.path)


def list_project_files(session: Session, project_id: str) -> list[SourceFile]:
    return list(session.scalars(project_files_query(project_id)))

