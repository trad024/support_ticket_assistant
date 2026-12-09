"""FAQ retrieval: Ollama embeddings (nomic-embed-text) stored and searched in Postgres/pgvector."""
import httpx
import psycopg

from src.config import get_settings, load_models
from src.data import load_faq
from src.http_client import retry_transient

TABLE = "faq_passages"


@retry_transient
async def embed(client: httpx.AsyncClient, texts: list[str]) -> list[list[float]]:
    m = load_models()["embedding"]
    r = await client.post(f"{get_settings().ollama_url}/api/embed", json={"model": m["model_id"], "input": texts})
    r.raise_for_status()
    return r.json()["embeddings"]


def _vec(v: list[float]) -> str:
    return "[" + ",".join(map(str, v)) + "]"  # pgvector text format: no extra python package needed


async def ingest(client: httpx.AsyncClient) -> int:
    """(Re)build the FAQ table. nomic needs task prefixes: 'search_document:' / 'search_query:'."""
    faq = load_faq()
    dim = load_models()["embedding"]["dim"]
    vectors = await embed(client, [f"search_document: {p['title']}. {p['text']}" for p in faq])
    async with await psycopg.AsyncConnection.connect(get_settings().pg_url) as conn:
        await conn.execute(f"DROP TABLE IF EXISTS {TABLE}")
        await conn.execute(f"CREATE TABLE {TABLE} (id text PRIMARY KEY, title text, text text, embedding vector({dim}))")
        async with conn.cursor() as cur:
            await cur.executemany(
                f"INSERT INTO {TABLE} (id, title, text, embedding) VALUES (%s, %s, %s, %s::vector)",
                [(p["id"], p["title"], p["text"], _vec(v)) for p, v in zip(faq, vectors)],
            )
    return len(faq)


async def search(client: httpx.AsyncClient, query: str, k: int = 3) -> list[dict]:
    """Top-k passages by cosine similarity: [{id, title, text, score}]."""
    [q] = await embed(client, [f"search_query: {query}"])
    # ponytail: one connection per search; use psycopg_pool if the API gets real traffic
    async with await psycopg.AsyncConnection.connect(get_settings().pg_url) as conn:
        rows = await (await conn.execute(
            f"SELECT id, title, text, 1 - (embedding <=> %s::vector) AS score FROM {TABLE} "
            f"ORDER BY embedding <=> %s::vector LIMIT %s", (_vec(q), _vec(q), k))).fetchall()
    return [{"id": r[0], "title": r[1], "text": r[2], "score": round(float(r[3]), 4)} for r in rows]
