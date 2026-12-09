"""Shared test fixtures."""
import pytest

from src.agent import graph as g
from src.agent.tools import REFUNDS
from src.prompts import load_prompt, versions
from src.prompts.registry import to_mlflow
from tests.test_agent import PASSAGES


def file_registry_load(name: str) -> tuple[str, str]:
    """Stand-in for registry.load without MLflow: newest git version, in MLflow {{var}} syntax.
    (extract uses v5 = the production version.)"""
    version = versions(name)[-1]
    return to_mlflow(load_prompt(name, version)[1]), f"{name}@test={version}"


@pytest.fixture
def fake(monkeypatch):
    REFUNDS.clear()
    monkeypatch.setattr(g.registry, "load", file_registry_load)

    async def fake_search(client, query, k=3):
        return PASSAGES[:k]
    monkeypatch.setattr(g, "search", fake_search)

    def use(llm):
        monkeypatch.setattr(g, "get_llm", lambda step, provider=None: llm)
    return use
