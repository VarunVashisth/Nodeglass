from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .exceptions import (
    ApplicationShuttingDown, GraphBusy, InvalidRepository, ResourceNotFound,
    ScanConflict, WorkerUnavailable,
)


def register_error_handlers(app: FastAPI) -> None:
    mappings = {
        ResourceNotFound: 404, InvalidRepository: 400, ScanConflict: 409,
        GraphBusy: 429, ApplicationShuttingDown: 503, WorkerUnavailable: 503,
    }
    for exception_type, status_code in mappings.items():
        async def handler(_request: Request, exc: Exception, code=status_code):
            return JSONResponse({"detail": str(exc)}, status_code=code)
        app.add_exception_handler(exception_type, handler)

