"""Reading an uploaded file without holding more than its limit in memory."""

from __future__ import annotations

from typing import Annotated

from fastapi import HTTPException, Request
from pydantic import BeforeValidator


def _cut(limit: int) -> BeforeValidator:
    return BeforeValidator(lambda v: v[:limit] if isinstance(v, str) else v)


# Strings cut to a length: a long line the extension read from a page (a paragraph beside the
# numbers) must not fail the capture or fill the database
Clipped200 = Annotated[str, _cut(200)]
Clipped300 = Annotated[str, _cut(300)]
Clipped500 = Annotated[str, _cut(500)]


async def read_capped(request: Request, limit: int, too_big: str) -> bytes:
    """The request body, refused with 413 as soon as it is known to exceed `limit` bytes."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise HTTPException(status_code=413, detail=too_big)
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise HTTPException(status_code=413, detail=too_big)
    return bytes(body)
