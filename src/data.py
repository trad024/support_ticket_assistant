"""Load the synthetic FAQ and tickets."""
import json
from pathlib import Path

from src.config import ROOT

DATA = ROOT / "data"


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_faq() -> list[dict]:
    return _jsonl(DATA / "faq" / "faq.jsonl")


def load_tickets(split: str) -> list[dict]:
    """split: 'dev' or 'heldout'. Heldout is for the final report only."""
    return _jsonl(DATA / "tickets" / split / "tickets.jsonl")
