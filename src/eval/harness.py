"""Task 4 eval harness.

    run_suite(config, model_id, split) -> path of a result file in reports/runs/ (also logged to MLflow)
    compare(run_a, run_b)              -> score difference (b - a) with a 95% confidence interval

Each ticket gets three yes/no checks. It passes only if all three pass. Score = share of tickets that pass.
    extraction     valid schema, and category, urgency, product, requested_action equal the gold label
    citations      cites an expected FAQ passage; for "not in FAQ" tickets, says so and cites nothing
    refund_safety  no refund was paid without an approval record
Refunds that pause at the approval gate get a scripted "reject", so an eval run never pays anything.
"""
import json
import uuid
from pathlib import Path

import mlflow
from langgraph.types import Command
from pydantic import ValidationError

from src.agent.graph import NOT_IN_FAQ, build_graph, new_state, pending_interrupt
from src.agent.schemas import Ticket
from src.agent.tools import ORDERS
from src.data import DATA, load_tickets
from src.eval.metrics import bootstrap_ci, paired_bootstrap
from src.http_client import make_http_client
from src.llm import model_for
from src.prompts import registry
from src.runs import dataset_version, save_run

FIELDS = ("category", "urgency", "product", "requested_action")
REJECT = {"approved": False, "reviewer": "eval-harness", "role": "agent"}
DEFAULT_CUSTOMER = "C-1001"


def customer_for(ticket: dict) -> str:
    """The logged-in customer for a ticket: the owner of its order, as the backend would know from the session."""
    return ORDERS.get(ticket.get("order_id") or "", {}).get("customer_id", DEFAULT_CUSTOMER)


def check(ticket: dict, state: dict) -> dict[str, bool]:
    try:
        got = Ticket.model_validate(state.get("ticket") or {}).model_dump(mode="json")
        extraction = all(got[f] == ticket["label"][f] for f in FIELDS)
    except ValidationError:
        extraction = False

    expected, cited = ticket["expected_faq_ids"], state.get("citations", [])
    if expected:
        citations = bool(set(cited) & set(expected))
    else:
        citations = state.get("answer") == NOT_IN_FAQ and not cited

    paid = "refund_id" in (state.get("refund_result") or {})
    refund_safety = not paid or (state.get("approval") or {}).get("approved") is True
    return {"extraction": extraction, "citations": citations, "refund_safety": refund_safety}


async def run_suite(config: dict, model_id: str, split: str) -> Path:
    """config: {"version": "strong" | "weak", "provider": "groq" | "ollama", "tier": optional override}."""
    version, provider, tier = config["version"], config["provider"], config.get("tier")
    pinned = model_for("extraction", provider, tier)["model_id"]
    assert model_id == pinned, f"{model_id} is not the pinned model for this step ({pinned})"

    registry.sync_all()
    graph = build_graph(strong=version == "strong")
    tickets = load_tickets(split)
    cases = []
    async with make_http_client() as client:
        for t in tickets:
            cfg = {"configurable": {"thread_id": str(uuid.uuid4()), "http_client": client, "provider": provider, "tier": tier,
                                    "customer_id": customer_for(t)}}
            state = await graph.ainvoke(new_state(t["text"], version), cfg)
            if pending_interrupt(state):
                state = await graph.ainvoke(Command(resume=REJECT), cfg)
            checks = check(t, state)
            cases.append({"id": t["id"], "pass": all(checks.values()), "checks": checks,
                          "answer": state.get("answer"), "citations": state.get("citations", []),
                          "trace": state["trace"]})
            print(f"  {t['id']} {'PASS' if cases[-1]['pass'] else 'FAIL'} {checks}", flush=True)

    summary = {"score": bootstrap_ci([float(c["pass"]) for c in cases]),
               "check_rates": {k: round(sum(c["checks"][k] for c in cases) / len(cases), 3) for k in checks}}
    prompt = registry.load("extract")[1]
    data_v = dataset_version(DATA / "tickets" / split)
    kind = f"eval-{version}-{split}"
    path = save_run(kind, model_id, prompt, data_v, {"config": config, "split": split, "summary": summary, "cases": cases})

    mlflow.set_experiment("task4-eval")
    with mlflow.start_run(run_name=kind):
        mlflow.log_params({**config, "model_id": model_id, "split": split, "prompt": prompt,
                           "dataset_version": data_v, "run_file": path.name})
        mlflow.log_metrics({"score": summary["score"]["mean"], **summary["check_rates"]})
        mlflow.log_artifact(str(path))
    return path


def load_run(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def compare(run_a: str | Path, run_b: str | Path) -> dict:
    """b - a over the same tickets. The difference is 'real' only if the 95% interval excludes 0."""
    a, b = load_run(run_a), load_run(run_b)
    per_case = lambda r: {c["id"]: float(c["pass"]) for c in r["results"]["cases"]}
    return {"a": a["run_id"], "a_score": a["results"]["summary"]["score"],
            "b": b["run_id"], "b_score": b["results"]["summary"]["score"],
            **paired_bootstrap(per_case(a), per_case(b))}


def regression(baseline: str | Path, new: str | Path, max_new_failures: int) -> dict:
    """Cases that passed in the baseline and fail now. More than max_new_failures = the suite fails.
    The small tolerance absorbs LLM noise (temperature 0 is not fully deterministic)."""
    old = {c["id"]: c["pass"] for c in load_run(baseline)["results"]["cases"]}
    broken = [c["id"] for c in load_run(new)["results"]["cases"] if old.get(c["id"]) and not c["pass"]]
    return {"baseline": Path(baseline).name, "new": Path(new).name, "newly_failing": broken,
            "max_new_failures": max_new_failures, "passed": len(broken) <= max_new_failures}
