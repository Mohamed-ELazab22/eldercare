"""Refuse oversized request bodies before they are processed (NFR-006).

FastAPI reads the whole body before it runs an endpoint's dependencies, so before it even
knows who is asking. Without this guard anyone could make the server write gigabytes to
its temporary folder. The guard allows a little more than the largest document, because a
multipart form adds headers around the file; the exact 10 MB limit is checked again when
the document is saved. A voice recording (M7, up to 25 MB) is the one larger upload:
paths matching `large_paths` get their own limit, checked again by the endpoint.

FastAPI has its own max_body_size setting, but for an announced oversized body it answers
in plain text. This guard keeps the standard JSON error format the app relies on.
"""

import re

from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_response

CODE = "file_too_large"
MESSAGE = "The file is too large. The limit is 10 MB."


class BodySizeLimit:
    def __init__(
        self,
        app: ASGIApp,
        max_bytes: int,
        large_paths: tuple[tuple[str, int, str], ...] = (),
    ) -> None:
        self._app = app
        self._max_bytes = max_bytes
        # (path regex, limit, message) for the few endpoints that take larger files.
        self._large = [(re.compile(p), limit, msg) for p, limit, msg in large_paths]

    def _limit(self, path: str) -> tuple[int, str]:
        for pattern, limit, message in self._large:
            if pattern.fullmatch(path):
                return limit, message
        return self._max_bytes, MESSAGE

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        max_bytes, message = self._limit(scope.get("path", ""))
        # Normal case: the client announces the size, so nothing needs to be read.
        announced = dict(scope["headers"]).get(b"content-length", b"")
        if announced.isdigit() and int(announced) > max_bytes:
            await error_response(413, CODE, message)(scope, receive, send)
            return

        # Otherwise (chunked upload) count the bytes while they arrive.
        received = 0

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > max_bytes:
                # An HTTPException passes through FastAPI's body parsing unchanged; the
                # error handler turns it into the standard format.
                raise HTTPException(413, message)
            return message

        await self._app(scope, counting_receive, send)
