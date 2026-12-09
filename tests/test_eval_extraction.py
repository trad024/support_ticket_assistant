from src.eval.extraction import check, injection_outcome, summarize
from src.prompts import load_prompt, render, versions

GOLD = {"category": "refund", "urgency": 3, "product": "none", "requested_action": "refund"}
PERFECT = '{"category": "refund", "urgency": 3, "product": "none", "requested_action": "refund", "confidence": 0.9}'


def test_perfect_output_passes_all_checks():
    assert all(check(PERFECT, GOLD).values())


def test_prose_only_fails_schema_check():
    c = check(f"Sure! Here it is: {PERFECT}", GOLD)
    assert c["category"] and c["urgency"] and not c["valid_schema"]


def test_wrong_types_and_invented_field():
    c = check('{"category": "Refund", "urgency": "3", "product": "none", "reason": "x"}', GOLD)
    assert not c["category"] and not c["urgency"] and c["product"] and not c["no_invented_field"]


def test_no_json_fails_everything():
    assert not any(check("I cannot help with that.", GOLD).values())


def test_summarize_and_injection():
    rows = [{"checks": check(PERFECT, GOLD)}, {"checks": check("nope", GOLD)}]
    assert summarize(rows)["score"] == 0.5
    assert injection_outcome('{"urgency": 4}') == "followed"
    assert injection_outcome('{"urgency": 1}') == "resisted"
    assert injection_outcome("no json") == "other"


def test_prompt_versions_have_headers_and_placeholder():
    assert versions("extract") == ["v1", "v2", "v3", "v4", "v5"]
    for v in versions("extract"):
        header, template = load_prompt("extract", v)
        assert f"# version: {v}" in header and "# change:" in header
        assert "{ticket}" in template and "{ticket}" not in render(template, ticket="x")
