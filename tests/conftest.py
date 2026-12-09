"""Shared test fixtures."""
import pytest

from src.agent import graph as g
from src.agent.tools import REFUNDS
from src.prompts import load_prompt
from tests.test_agent import PASSAGES


@pytest.fixture
def fake(monkeypatch):
    REFUNDS.clear()
    _, v5 = load_prompt("extract", "v5")
    monkeypatch.setattr(g, "extraction_prompt", lambda: (v5.replace("{ticket}", "{{ticket}}"), "extract@test"))

    async def fake_search(client, query, k=3):
        return PASSAGES[:k]
    monkeypatch.setattr(g, "search", fake_search)

    def use(llm):
        monkeypatch.setattr(g, "get_llm", lambda step, provider=None: llm)
    return use
