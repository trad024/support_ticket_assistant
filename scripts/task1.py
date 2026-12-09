"""Task 1: run the foundation experiments and write one run file per item.

    python -m scripts.task1 --provider ollama --items tokens,sampling,structured,tools
    python -m scripts.task1 --provider groq   --items tokens,context,sampling,structured,tools,cost
"""
import argparse

from lmnr import Laminar, observe

from src import foundations as f
from src.config import load_models
from src.data import DATA
from src.llm import model_for
from src.runs import dataset_version, save_run
from src.tracing import init_tracing

ITEMS = {
    "tokens": (f.tokens, "extraction"),
    "context": (f.context_limit, "extraction"),
    "sampling": (f.sampling, "extraction"),
    "structured": (f.structured, "extraction"),
    "tools": (f.tool_calling, "plan_action"),
    "cost": (f.cost, "extraction"),
}


@observe(name="task1")
def run_item(item: str, provider: str):
    fn, step = ITEMS[item]
    model_id = model_for(step, provider)["model_id"] if item != "cost" else "see results.models"
    result = fn(provider)
    trace_id = Laminar.get_trace_id()
    return save_run(f"task1-{item}-{provider}", model_id, "extract/v1",
                    dataset_version(DATA), result, trace_id=str(trace_id) if trace_id else None)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--provider", default=load_models()["default_provider"])
    p.add_argument("--items", default=",".join(ITEMS))
    args = p.parse_args()
    init_tracing()
    for item in args.items.split(","):
        print(f"{item:<11} -> {run_item(item, args.provider)}")
    Laminar.flush()  # send buffered spans before the process exits


if __name__ == "__main__":
    main()
