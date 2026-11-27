from fastapi import APIRouter

from .routes import execution, files, flows, graphs, health, projects, scans, symbols

api_router = APIRouter()
for resource_router in (
    health.router, projects.router, scans.router, files.router, symbols.router,
    graphs.router, flows.router, execution.router,
):
    api_router.include_router(resource_router)

