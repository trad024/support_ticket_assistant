"""Parse a model's raw extraction output. Shared by Task 1, the Task 2 scorer and the agent."""
import json
import re

from pydantic import ValidationError

from src.agent.schemas import Ticket


def find_json_object(raw: str) -> tuple[dict | None, bool]:
    """Return (the first {...} object in the text or None, whether there was text around it)."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    match = re.search(r"\{.*\}", text, flags=re.S)
    if not match:
        return None, False  # no JSON at all: that is "invalid_json", not "text around json"
    try:
        obj = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None, match.group(0) != text
    return (obj if isinstance(obj, dict) else None), match.group(0) != text


def parse_ticket(raw: str) -> tuple[Ticket | None, list[str]]:
    """Strict parse. Return (ticket, failure causes) with causes like 'enum:category', 'text_around_json'.

    The output must be the JSON object only (code fences tolerated). The object found inside extra
    text is still validated, so reports show the schema errors hidden behind the prose.
    """
    obj, extra_text = find_json_object(raw)
    causes = ["text_around_json"] if extra_text else []
    if obj is None:
        return None, causes + ["invalid_json"]
    try:
        ticket = Ticket.model_validate(obj)
    except ValidationError as e:
        return None, causes + [f"{err['type']}:{err['loc'][0] if err['loc'] else '?'}" for err in e.errors()]
    return (None, causes) if causes else (ticket, [])
