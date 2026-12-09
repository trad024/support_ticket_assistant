import asyncio

import httpx
import psycopg

from src.config import Settings


async def _http_ok(client: httpx.AsyncClient, url: str) -> bool:
    try:
        r = await client.get(url)
        r.raise_for_status()
        return True
    except httpx.HTTPError:
        return False


async def _pg_ok(pg_url: str) -> bool:
    try:
        async with await psycopg.AsyncConnection.connect(pg_url, connect_timeout=3) as conn:
            await conn.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False


async def check_all(client: httpx.AsyncClient, s: Settings) -> dict[str, bool]:
    pg, mlflow, ollama = await asyncio.gather(
        _pg_ok(s.pg_url),
        _http_ok(client, f"{s.mlflow_tracking_uri}/health"),
        _http_ok(client, f"{s.ollama_url}/api/tags"),
    )
    return {"postgres": pg, "mlflow": mlflow, "ollama": ollama}
