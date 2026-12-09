from src.agent.tools import get_order_status
from src.agent.parsing import parse_ticket

GOOD = '{"category": "refund", "urgency": 3, "product": "none", "requested_action": "refund", "confidence": 0.9}'


def test_parse_valid_with_code_fence():
    ticket, errs = parse_ticket(f"```json\n{GOOD}\n```")
    assert ticket and errs == []


def test_parse_failure_causes():
    assert parse_ticket("not json")[1] == ["invalid_json"]
    bad = '{"category": "Billing", "urgency": 5, "product": "none", "requested_action": "refund", "confidence": 0.9, "x": 1}'
    assert set(parse_ticket(bad)[1]) == {"enum:category", "less_than_equal:urgency", "extra_forbidden:x"}
    # valid object wrapped in prose still fails, but only for the prose
    assert parse_ticket(f"Here is the JSON:\n```\n{GOOD}\n```\nHope it helps") == (None, ["text_around_json"])


def test_order_tool_rejects_bad_format():
    assert "error" in get_order_status.invoke({"order_id": "170321"})
    assert get_order_status.invoke({"order_id": "ORD-170321"})["status"] == "delivered"
