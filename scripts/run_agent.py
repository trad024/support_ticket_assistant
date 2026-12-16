"""Run the agent (Task 3's `make run-strong` / `make run-weak`).

    python -m scripts.run_agent strong                         # the 4 demo tickets, asks you to approve refunds
    python -m scripts.run_agent weak
    python -m scripts.run_agent strong -m "Refund ORD-170321" --decision approve --reviewer amina

Each ticket writes a run file in reports/runs/ with the full state trace and the Laminar trace id.
"""
import argparse
import asyncio
import uuid

from lmnr import Laminar, observe

from src.agent.graph import build_graph, dumps, new_state, pending_interrupt, trace_text
from src.config import load_models
from src.data import DATA
from src.http_client import make_http_client
from src.llm import model_for
from src.prompts import registry
from src.runs import dataset_version, save_run
from src.tracing import init_tracing
from langgraph.types import Command

DEMO = [  # SYNTHETIC
    "How much does a replacement SIM cost?",                                   # answered from the FAQ
    "Do you sell iPhones?",                                                     # not in FAQ
    "Where is my order ORD-118902?",                                            # tool: get_order_status
    "I paid 45 TND twice for order ORD-170321. Please refund one payment.",    # refund -> approval gate
]


def ask_human(request: dict, args) -> dict:
    if args.decision != "ask":
        return {"approved": args.decision == "approve", "reviewer": args.reviewer, "role": args.role}
    print(f"\n>>> APPROVAL NEEDED: {dumps(request)}")
    ok = input("Approve this refund? [y/N] ").strip().lower() == "y"
    reviewer = input("Your name: ").strip()
    role = "supervisor" if request.get("needs_supervisor") and input("Are you a supervisor? [y/N] ").lower() == "y" else "agent"
    return {"approved": ok, "reviewer": reviewer, "role": role}


@observe(name="agent-run")
async def run_one(graph, version: str, message: str, provider: str, client, args) -> dict:
    cfg = {"configurable": {"thread_id": str(uuid.uuid4()), "http_client": client, "provider": provider,
                            "customer_id": args.customer}}
    Laminar.set_trace_session_id(cfg["configurable"]["thread_id"])
    out = await graph.ainvoke(new_state(message, version), cfg)
    if request := pending_interrupt(out):
        out = await graph.ainvoke(Command(resume=ask_human(request, args)), cfg)
    trace_id = Laminar.get_trace_id()
    return {"state": out, "trace_id": str(trace_id) if trace_id else None}


async def main(args):
    init_tracing()
    strong = args.version == "strong"
    graph = build_graph(strong=strong)
    registry.sync_all()                       # new prompt files -> MLflow before loading by alias
    label = registry.load("extract")[1]
    async with make_http_client() as client:
        for message in [args.message] if args.message else DEMO:
            r = await run_one(graph, args.version, message, args.provider, client, args)
            state = r["state"]
            path = save_run(f"agent-{args.version}-{args.provider}", model_for("extraction", args.provider)["model_id"],
                            label, dataset_version(DATA / "faq"),
                            {"message": message, "trace": state["trace"], "response": state["response"]}, r["trace_id"])
            print(f"\n=== {message}\n{trace_text(state)}\n-> {path.name}")
    Laminar.flush()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("version", choices=["strong", "weak"])
    ap.add_argument("-m", "--message")
    ap.add_argument("--provider", default=load_models()["default_provider"])
    ap.add_argument("--decision", choices=["ask", "approve", "reject"], default="ask")
    ap.add_argument("--reviewer", default="")
    ap.add_argument("--role", choices=["agent", "supervisor"], default="agent")
    ap.add_argument("--customer", default="C-1001", help="the logged-in customer (stands in for authentication)")
    asyncio.run(main(ap.parse_args()))
