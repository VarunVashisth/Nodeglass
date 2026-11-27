from dataclasses import dataclass

from sqlalchemy.orm import sessionmaker

from ..services.graph_service import GraphService
from ..workers.scans import ScanManager


@dataclass(slots=True)
class ApplicationResources:
    sessions: sessionmaker
    scans: ScanManager
    graphs: GraphService

