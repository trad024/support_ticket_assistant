"""Ground rules as tests: pinned model IDs only, every step resolves, run files carry the required fields."""
import json

from src.config import load_models
from src.llm import model_for
from src.runs import save_run


def _all_entries(cfg):
    for provider, p in cfg["providers"].items():
        for tier, m in p["tiers"].items():
            yield provider, tier, m
    yield "ollama", "embedding", cfg["embedding"]


def test_no_floating_aliases():
    for provider, tier, m in _all_entries(load_models()):
        assert "latest" not in m["model_id"], f"{provider}/{tier} uses a floating alias"
        if provider == "ollama":
            assert ":" in m["model_id"], f"{provider}/{tier} has no explicit tag"
            assert m.get("digest"), f"{provider}/{tier} has no digest: fill it from `ollama list`"


def test_every_step_resolves_on_every_provider():
    cfg = load_models()
    for provider in cfg["providers"]:
        for step in cfg["steps"]:
            assert model_for(step, provider)["model_id"]


def test_run_file_has_required_fields(tmp_path, monkeypatch):
    monkeypatch.setattr("src.runs.RUNS_DIR", tmp_path)
    path = save_run("smoke", "m-1", "v1", "abc123", {"ok": True})
    rec = json.loads(path.read_text(encoding="utf-8"))
    for key in ("run_id", "date", "model_id", "prompt_version", "dataset_version"):
        assert rec[key]
