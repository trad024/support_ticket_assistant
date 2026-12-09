"""Embed the FAQ into pgvector. Safe to re-run (rebuilds the table).

    python -m scripts.ingest_faq
    python -m scripts.ingest_faq --query "how much is a new SIM?"
"""
import argparse
import asyncio

from src.agent.rag import ingest, search
from src.http_client import make_http_client


async def main(query: str | None):
    async with make_http_client() as client:
        print(f"ingested {await ingest(client)} passages")
        if query:
            for p in await search(client, query):
                print(f"{p['score']:.3f}  {p['id']}  {p['title']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--query")
    asyncio.run(main(ap.parse_args().query))
