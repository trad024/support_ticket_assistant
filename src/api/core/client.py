import httpx
from fastapi import Request


def make_http_client(timeout_s: float) -> httpx.AsyncClient:
    """One shared client per process: connection pooling + explicit timeouts."""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_s),
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
    )


async def get_http_client(request: Request) -> httpx.AsyncClient:
    """Dependency: routes receive the shared client; tests override this."""
    return request.app.state.http_client
