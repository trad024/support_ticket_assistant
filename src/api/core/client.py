import httpx
from fastapi import Request

from src.http_client import make_http_client  # noqa: F401  (re-exported for main.py)


async def get_http_client(request: Request) -> httpx.AsyncClient:
    """Dependency: routes receive the shared client; tests override this."""
    return request.app.state.http_client
