import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI


@asynccontextmanager
async def application_lifespan(app: FastAPI):
    try:
        yield
    finally:
        resources = app.state.resources
        resources.scans.begin_shutdown()
        await asyncio.to_thread(resources.scans.finish_shutdown)
        resources.sessions.kw["bind"].dispose()

