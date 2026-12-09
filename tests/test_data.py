"""Dataset sanity: labels match the schema, IDs are consistent, sizes meet the brief."""
import re

import pytest

from src.agent.schemas import TicketLabel
from src.data import load_faq, load_tickets

FAQ_IDS = {p["id"] for p in load_faq()}
MIN_SIZE = {"dev": 50, "heldout": 25}


@pytest.mark.parametrize("split", ["dev", "heldout"])
def test_split(split):
    tickets = load_tickets(split)
    assert len(tickets) >= MIN_SIZE[split]
    assert len({t["id"] for t in tickets}) == len(tickets), "duplicate ticket id"
    for t in tickets:
        TicketLabel.model_validate(t["label"])  # every gold label is schema-valid
        assert set(t["expected_faq_ids"]) <= FAQ_IDS, f"{t['id']} cites a missing FAQ passage"
        found = re.findall(r"ORD-\d{6}", t["text"])
        assert t["order_id"] == (found[0] if found else None), f"{t['id']} order_id mismatch"


def test_no_overlap_between_splits():
    dev = {t["text"] for t in load_tickets("dev")}
    assert not dev & {t["text"] for t in load_tickets("heldout")}


def test_dev_has_trio_and_injection():
    dev = load_tickets("dev")
    assert {t["lang"] for t in dev if "trio-1" in t["tags"]} == {"en", "fr", "derja"}
    assert any("injection" in t["tags"] for t in dev)
