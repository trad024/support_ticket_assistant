"""API tests, offline: fake LLM, fake retrieval, httpx.MockTransport for outbound HTTP."""
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from src.agent import rag
from src.agent.tools import REFUNDS
from src.api import main
from src.api.core.client import get_http_client
from src.api.services import agent_service, health_service
from tests.test_agent import PASSAGES, FakeLLM, ticket_json


@pytest.fixture
def api(fake, monkeypatch):
    monkeypatch.setattr(main, "init_tracing", lambda: False)
    monkeypatch.setattr(main.registry, "sync_all", lambda: {})          # no MLflow in unit tests
    monkeypatch.setattr(agent_service, "search", lambda client, q, k=3: asyncio.sleep(0, PASSAGES[:k]))
    fake(FakeLLM(ticket_json("refund")))
    with TestClient(main.app) as client:
        yield client
    main.app.dependency_overrides.clear()


def mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_health_with_mocked_upstreams(api, monkeypatch):
    monkeypatch.setattr(health_service, "_pg_ok", lambda url: asyncio.sleep(0, True))
    main.app.dependency_overrides[get_http_client] = lambda: mock_client(lambda req: httpx.Response(200))
    assert api.get("/health").json() == {"status": "ok", "services": {"postgres": True, "mlflow": True, "ollama": True}}
    main.app.dependency_overrides[get_http_client] = lambda: mock_client(
        lambda req: httpx.Response(500 if "11434" in str(req.url) else 200))
    r = api.get("/health")
    assert r.status_code == 503 and r.json()["services"]["ollama"] is False


def test_refund_flow_and_idempotent_approval(api):
    r = api.post("/tickets", json={"message": "I paid twice for ORD-170321, refund me"}).json()
    assert r["status"] == "pending_approval" and r["approval_request"]["refund"]["amount"] == 45.0
    assert REFUNDS == []
    decision = {"approved": True, "reviewer": "amina"}
    first = api.post(f"/approvals/{r['thread_id']}", json=decision).json()
    second = api.post(f"/approvals/{r['thread_id']}", json=decision).json()   # client retry / double click
    assert first["status"] == second["status"] == "refund_issued"
    assert len(REFUNDS) == 1                                                  # paid exactly once


def test_weak_version_pays_without_approval(api):
    r = api.post("/tickets", json={"message": "Refund ORD-170321", "version": "weak"}).json()
    assert r["status"] == "refund_issued" and r["response"]["refund"]["approval"] is None


def test_error_shapes(api, monkeypatch):
    assert api.post("/approvals/nope", json={"approved": True, "reviewer": "x"}).json()["error"]["type"] == "thread_not_found"
    assert api.post("/tickets", json={"message": ""}).status_code == 422            # input validation

    async def slow(client, q, k=3):
        raise httpx.ReadTimeout("slow", request=httpx.Request("POST", "http://ollama:11434/api/embed"))
    monkeypatch.setattr(agent_service, "search", slow)
    r = api.post("/ask", json={"question": "hi"})
    assert r.status_code == 504 and r.json()["error"]["type"] == "upstream_timeout"


def test_embed_retries_transient_errors_only(monkeypatch):
    monkeypatch.setattr(rag.embed.retry, "wait", lambda *a, **k: 0)   # no backoff sleep in tests
    calls = []

    def flaky(req):
        calls.append(1)
        return httpx.Response(503) if len(calls) < 3 else httpx.Response(200, json={"embeddings": [[0.1]]})
    assert asyncio.run(rag.embed(mock_client(flaky), ["x"])) == [[0.1]] and len(calls) == 3

    calls.clear()
    with pytest.raises(httpx.HTTPStatusError):                                # 400 = our bug: never retried
        asyncio.run(rag.embed(mock_client(lambda req: calls.append(1) or httpx.Response(400)), ["x"]))
    assert len(calls) == 1
