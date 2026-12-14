"""Task 6: replay the extraction step on two models and compare quality, cost and speed.

    python -m src.eval.replay

Same rules as the agent: one try, one retry if the output is invalid.
A ticket is a success when the output is valid and all four fields equal the gold label (same check as Task 4).
"""
import math
import time
from pathlib import Path

import yaml
from langchain_core.messages import HumanMessage
from lmnr import Laminar, observe

from src.agent.graph import MAX_EXTRACT_ATTEMPTS
from src.agent.parsing import parse_ticket
from src.config import ROOT
from src.data import DATA, load_tickets
from src.eval.harness import FIELDS, compare
from src.eval.metrics import bootstrap_ci
from src.llm import get_llm, model_for
from src.prompts import registry
from src.runs import dataset_version, save_run
from src.tracing import init_tracing


def p95(values: list[float]) -> float:
    """95% of the values are at or below this one."""
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


@observe(name="replay-extraction")
def run_ticket(ticket: dict, template: str, tier: str) -> dict:
    llm, price = get_llm("extraction", "groq", tier), model_for("extraction", "groq", tier)
    cost, seconds, tries = 0.0, 0.0, []
    for _ in range(MAX_EXTRACT_ATTEMPTS):
        start = time.perf_counter()
        msg = llm.invoke([HumanMessage(registry.fill(template, ticket=ticket["text"]))])
        seconds += time.perf_counter() - start
        usage = msg.usage_metadata
        cost += (usage["input_tokens"] * price["usd_per_1m_in"] + usage["output_tokens"] * price["usd_per_1m_out"]) / 1e6
        result, errors = parse_ticket(msg.content)
        tries.append({"raw": msg.content, "errors": errors,
                      "groq_seconds": (msg.response_metadata.get("token_usage") or {}).get("total_time")})
        if result:
            break
    got = result.model_dump(mode="json") if result else {}
    wrong = [f for f in FIELDS if got.get(f) != ticket["label"][f]]
    return {"id": ticket["id"], "pass": not wrong, "valid": result is not None, "wrong_fields": wrong,
            "cost_usd": cost, "seconds": seconds, "tries": tries, "trace_id": str(Laminar.get_trace_id())}


def replay(tier: str, template: str, label: str, split: str) -> Path:
    cases = []
    for ticket in load_tickets(split):
        cases.append(run_ticket(ticket, template, tier))
        print(f"  {tier} {ticket['id']} {'PASS' if cases[-1]['pass'] else 'FAIL'} {cases[-1]['seconds']:.1f}s", flush=True)
        time.sleep(6)                    # stay under Groq's tokens-per-minute limit: waiting on it would ruin the latency
    total_cost, successes = sum(c["cost_usd"] for c in cases), sum(c["pass"] for c in cases)
    summary = {"score": bootstrap_ci([float(c["pass"]) for c in cases]), "successes": successes,
               "valid_rate": sum(c["valid"] for c in cases) / len(cases),
               "retries": sum(len(c["tries"]) - 1 for c in cases),
               "cost_usd": total_cost, "cost_per_call_usd": total_cost / len(cases),
               "cost_per_success_usd": total_cost / successes if successes else None,
               "p95_seconds": p95([c["seconds"] for c in cases])}
    print(tier, summary)
    return save_run(f"replay-{tier}-{split}", model_for("extraction", "groq", tier)["model_id"], label,
                    dataset_version(DATA / "tickets" / split), {"tier": tier, "split": split, "summary": summary, "cases": cases})


if __name__ == "__main__":
    assert p95(list(range(1, 101))) == 95
    init_tracing()
    rule = yaml.safe_load((ROOT / "config" / "eval.yaml").read_text(encoding="utf-8"))["tier_choice"]
    registry.sync_all()
    template, label = registry.load("extract")
    current = replay(rule["current_tier"], template, label, rule["split"])
    cheaper = replay(rule["cheaper_tier"], template, label, rule["split"])
    result = compare(current, cheaper)         # cheaper minus current
    accepted = result["diff"] >= -rule["max_quality_drop"]
    print("comparison:", result)
    print("cheaper model accepted:", accepted)
    path = save_run("replay-decision", "none", label, "none", {"rule": rule, "comparison": result, "cheaper_accepted": accepted})
    print(current.name, cheaper.name, path.name)
    Laminar.flush()
