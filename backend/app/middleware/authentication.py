import secrets

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class LaunchAuthenticationMiddleware:
    def __init__(self, app: ASGIApp, token: str, origin: str):
        self.app = app
        self._authorization = f"Bearer {token}"
        self._origin = origin

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        source = headers.get("origin")
        if source and source != self._origin:
            await JSONResponse({"detail": "Origin is not allowed"}, status_code=403)(scope, receive, send)
            return
        if scope["method"] != "OPTIONS" and not secrets.compare_digest(
            headers.get("authorization", ""), self._authorization
        ):
            await JSONResponse({"detail": "Launch authentication required"}, status_code=401)(scope, receive, send)
            return
        await self.app(scope, receive, send)
