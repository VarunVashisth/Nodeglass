from fastapi import Request

from ..core.resources import ApplicationResources


def resources(request: Request) -> ApplicationResources:
    return request.app.state.resources

