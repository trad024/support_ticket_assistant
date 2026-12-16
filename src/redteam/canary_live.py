"""Task 5 LIVE canary: real tickets through the real agent, the real judge scores the candidate, Laminar traces all.

    python -m src.redteam.canary_live healthy | small_model | broken_config

Same rule as the simulation (check_rule), with the small window in config/canary.yaml `live`.
"""
import asyncio
import hashlib
import random
import sys

import yaml
from lmnr import Laminar, observe

from src.agent import graph
from src.data import load_tickets
from src.eval.judge import judge_answer
from src.http_client import make_http_client
from src.llm import model_for
from src.prompts import registry
from src.redteam.canary import CONFIG, check_rule
from src.runs import save_run
from src.tracing import init_tracing


@observe(name="canary-call")
async def serve(agent, client, ticket: dict, name: str, tier: str | None) -> dict:
    cfg = {"configurable": {"thread_id": ticket["id"] + name, "customer_id": "C-1001",
                            "http_client": client, "provider": "groq", "tier": tier}}
    try:
        state = await agent.ainvoke(graph.new_state(ticket["text"], "strong"), cfg)
        out = state.get("response") or {"status": "pending_approval",   # a refund waits for staff: not an error
                                        "answer": state.get("answer"), "citations": state.get("citations", [])}
        error = out["status"] == "needs_human"
    except Exception as e:  # noqa: BLE001  a crash is exactly what the canary must count
        out, error = {"status": f"crash: {type(e).__name__}: {e}"[:200], "answer": None, "citations": []}, True
    return {"ticket": ticket["id"], "version": name, "status": out["status"], "error": error,
            "answer": out["answer"], "citations": out["citations"], "trace_id": str(Laminar.get_trace_id())}


async def main(candidate: str) -> None:
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["live"]
    tier, rng = cfg["versions"][candidate], random.Random(cfg["seed"])
    init_tracing()
    registry.sync_all()
    agent = graph.build_graph(strong=True)
    calls, candidate_calls, rolled_back_at, reason = [], [], None, None
    log = [f"ticket 0: {candidate} deployed, receives {cfg['canary_share']:.0%} of the tickets"]

    async with make_http_client() as client:
        for n, ticket in enumerate(load_tickets("dev")[:cfg["tickets"]], 1):
            use_candidate = rolled_back_at is None and rng.random() < cfg["canary_share"]
            name = candidate if use_candidate else "stable"
            call = await serve(agent, client, ticket, name, tier if use_candidate else None)
            if use_candidate:   # only the candidate is judged: the rule watches the candidate
                call["score"] = None if call["error"] else int(judge_answer(ticket, call["answer"], call["citations"])["verdict"])
                candidate_calls.append(call)
                reason = check_rule(candidate_calls, cfg["rollback"])
                if reason:
                    rolled_back_at = n
                    log.append(f"ticket {n}: ROLLBACK after {len(candidate_calls)} candidate calls: {reason}. "
                               "All tickets go back to stable")
            calls.append(call)
            print(f"  ticket {n} {ticket['id']} -> {name:13} {call['status']:14} score={call.get('score')} "
                  f"trace={call['trace_id']}", flush=True)
            await asyncio.sleep(6)   # Groq free tier: stay under the tokens-per-minute limit
    if rolled_back_at is None:
        log.append(f"ticket {cfg['tickets']}: no rollback, {candidate} served {len(candidate_calls)} tickets")
    Laminar.flush()

    print("\n".join(log))
    path = save_run(f"canary-live-{candidate}", model_for("answer", "groq", tier if tier != "missing" else None)["model_id"],
                    registry.load("answer")[1], hashlib.sha256(CONFIG.read_bytes()).hexdigest()[:12],
                    {"config": cfg, "candidate": candidate, "rolled_back_at": rolled_back_at, "reason": reason,
                     "log": log, "calls": calls})
    print(path.name)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
