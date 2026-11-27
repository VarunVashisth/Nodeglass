import logging
import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from typing import Callable

from sqlalchemy.orm import sessionmaker

from ..core.exceptions import ApplicationShuttingDown, ScanConflict, WorkerUnavailable
from ..repositories.projects import get_project
from ..schemas.scans import ScanStatus
from ..services.scanner import ScanCancelled, scan as scan_repository

ScanFunction = Callable[..., None]


class ScanManager:
    """Owns the single analysis worker and its thread-safe, in-memory job state."""

    def __init__(self, sessions: sessionmaker, scan_function: ScanFunction = scan_repository):
        self._sessions = sessions
        self._scan = scan_function
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="analysis")
        self._jobs: dict[str, ScanStatus] = {}
        self._lock = Lock()
        self._cancellation = Event()
        self._closing = False

    def _run(self, project_id: str, progress: ScanStatus) -> None:
        try:
            with self._sessions() as session:
                self._scan(
                    session, get_project(session, project_id), progress, self._cancellation.is_set
                )
        except ScanCancelled:
            progress.update(status="cancelled", phase="cancelled")
        except Exception as exc:
            logging.getLogger(__name__).exception("Repository scan failed")
            progress.update(status="error", message=str(exc))

    def start(self, project_id: str) -> ScanStatus:
        with self._sessions() as session:
            get_project(session, project_id)
        with self._lock:
            if self._closing:
                raise ApplicationShuttingDown("Application is shutting down")
            if any(job["status"] == "running" for job in self._jobs.values()):
                raise ScanConflict("An analysis is already running")
            self._cancellation.clear()
            progress: ScanStatus = {
                "status": "running", "scan_id": secrets.token_hex(12),
                "discovered": 0, "parsed": 0, "skipped": 0, "errors": 0,
            }
            self._jobs[project_id] = progress
            try:
                self._executor.submit(self._run, project_id, progress)
            except RuntimeError as exc:
                progress.update(status="error", message="Worker unavailable")
                raise WorkerUnavailable("Worker unavailable") from exc
            return dict(progress)

    def cancel(self, project_id: str) -> ScanStatus:
        with self._sessions() as session:
            get_project(session, project_id)
        with self._lock:
            job = self._jobs.get(project_id)
            if job and job["status"] == "running":
                self._cancellation.set()
            return dict(job or {"status": "idle"})

    def status(self, project_id: str) -> ScanStatus:
        with self._sessions() as session:
            get_project(session, project_id)
        with self._lock:
            return dict(self._jobs.get(project_id, {"status": "idle"}))

    def begin_shutdown(self) -> None:
        with self._lock:
            self._closing = True
            self._cancellation.set()

    def finish_shutdown(self) -> None:
        self._executor.shutdown(wait=True, cancel_futures=True)
        with self._lock:
            for job in self._jobs.values():
                if job["status"] == "running":
                    job.update(status="cancelled", phase="cancelled")

