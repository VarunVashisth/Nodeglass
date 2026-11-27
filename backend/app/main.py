from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.router import api_router
from .core.config import Settings
from .core.error_handlers import register_error_handlers
from .core.lifecycle import application_lifespan
from .core.resources import ApplicationResources
from .db.database import make_database
from .services.graph_builder import build_graph
from .services.graph_service import GraphService
from .services.scanner import scan
from .workers.scans import ScanManager
from .middleware.authentication import LaunchAuthenticationMiddleware


def create_app(database_path: Path, token: str, origin="http://127.0.0.1:5173"):
    settings = Settings(database_path=database_path, launch_token=token, allowed_origin=origin)
    settings.validate()
    sessions = make_database(database_path)
    app = FastAPI(
        title="Nodeglass",
        lifespan=application_lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    # Explicit injection points preserve testability without coupling workers or graphs to HTTP.
    app.state.resources = ApplicationResources(
        sessions=sessions,
        # Resolve the injected implementation per job so tests and future adapters can
        # replace it without rebuilding the application-owned executor.
        scans=ScanManager(sessions, scan_function=lambda *args: scan(*args)),
        graphs=GraphService(sessions, builder=build_graph),
    )
    app.state.sessions = sessions
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.allowed_origin],
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

    app.add_middleware(LaunchAuthenticationMiddleware, token=token, origin=origin)
    register_error_handlers(app)
    app.include_router(api_router)
    return app
