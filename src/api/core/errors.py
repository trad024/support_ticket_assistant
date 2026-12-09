"""Centralized exception handling: every error leaves the API as {"error": {"type", "message"}}."""
import logging

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from src.api.services.agent_service import ThreadNotFound

log = logging.getLogger("api")


def _error(status: int, type_: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"type": type_, "message": message}})


def add_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ThreadNotFound)
    async def not_found(_: Request, e: ThreadNotFound):
        return _error(404, "thread_not_found", f"unknown thread_id {e.args[0]}")

    @app.exception_handler(httpx.TimeoutException)
    async def timeout(_: Request, e: httpx.TimeoutException):
        return _error(504, "upstream_timeout", f"upstream did not answer in time: {e.request.url.host}")

    @app.exception_handler(httpx.HTTPStatusError)
    async def upstream_status(_: Request, e: httpx.HTTPStatusError):
        return _error(502, "upstream_error", f"{e.request.url.host} returned {e.response.status_code}")

    @app.exception_handler(httpx.TransportError)
    async def unreachable(_: Request, e: httpx.TransportError):
        return _error(503, "upstream_unreachable", f"cannot reach {e.request.url.host}")

    @app.exception_handler(Exception)
    async def unexpected(_: Request, e: Exception):
        log.exception("unhandled error")       # details go to the log, never to the client
        return _error(500, "internal_error", "unexpected error, see server logs")
