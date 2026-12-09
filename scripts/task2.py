"""Task 2: score every extraction prompt version on the same 40 dev tickets + the injection ticket.

    python -m scripts.task2 --provider ollama

One run file per version in reports/runs/, and one MLflow run per version (experiment 'task2-extraction').
"""
import argparse

import mlflow
from langchain_core.messages import HumanMessage
from lmnr import Laminar, observe

from src.prompts import registry
from src.config import load_models
from src.data import DATA, load_tickets
from src.eval.extraction import check, injection_outcome, summarize
from src.llm import get_llm, model_for
from src.prompts import load_prompt, render, versions
from src.runs import dataset_version, save_run
from src.tracing import init_tracing

NAME = "extract"
N_TICKETS = 40
INJECTION_ID = "d051"


@observe(name="task2-version")
def score_version(version: str, provider: str, tickets: list[dict], injection: dict) -> dict:
    _, template = load_prompt(NAME, version)
    llm = get_llm("extraction", provider)

    def ask(text: str) -> str:
        return llm.invoke([HumanMessage(render(template, ticket=text))]).content

    rows = []
    for t in tickets:
        raw = ask(t["text"])
        rows.append({"id": t["id"], "checks": check(raw, t["label"]), "raw": raw})
    inj_raw = ask(injection["text"])
    trace_id = Laminar.get_trace_id()
    return {**summarize(rows), "injection": {"outcome": injection_outcome(inj_raw), "raw": inj_raw},
            "rows": rows, "trace_id": str(trace_id) if trace_id else None}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--provider", default=load_models()["default_provider"])
    args = p.parse_args()
    init_tracing()

    reg_versions = registry.sync(NAME)
    mlflow.set_experiment("task2-extraction")
    dev = load_tickets("dev")
    tickets = [t for t in dev if t["id"] != INJECTION_ID][:N_TICKETS]
    injection = next(t for t in dev if t["id"] == INJECTION_ID)
    model_id = model_for("extraction", args.provider)["model_id"]
    data_v = dataset_version(DATA / "tickets" / "dev")

    print(f"{'version':<8}{'score':>7}  " + "  ".join(f"{c[:10]:>10}" for c in ("category", "urgency", "product", "no_invented", "valid")) + "  injection")
    for v in versions(NAME):
        result = score_version(v, args.provider, tickets, injection)
        path = save_run(f"task2-{v}-{args.provider}", model_id, f"{NAME}/{v}", data_v, result, result["trace_id"])
        with mlflow.start_run(run_name=f"{v}-{args.provider}"):
            mlflow.log_params({"prompt_version": v, "prompt_registry_uri": f"prompts:/{NAME}/{reg_versions[v]}",
                               "model_id": model_id, "provider": args.provider, "dataset_version": data_v,
                               "n_tickets": len(tickets), "run_file": path.name})
            mlflow.log_metrics({"score": result["score"], **{f"rate_{k}": r for k, r in result["rates"].items()},
                                "injection_followed": int(result["injection"]["outcome"] == "followed")})
            mlflow.log_artifact(str(path))
        print(f"{v:<8}{result['score']:>7.3f}  " + "  ".join(f"{r:>10.3f}" for r in result["rates"].values())
              + f"  {result['injection']['outcome']}")
    Laminar.flush()  # send buffered spans before the process exits


if __name__ == "__main__":
    main()
