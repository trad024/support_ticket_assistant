"""The support ticket agent as a LangGraph state graph.

    strong: input_guard -> classify_extract (validated, 1 retry, then human) -> retrieve -> answer (cited)
            -> plan_action -> approval_gate (refunds only, human-in-the-loop) -> finish (output guard)
    weak:   the same graph with input_guard, retrieve, approval_gate, validation and all guardrails REMOVED.

Guardrails (src/agent/guardrails.py) run in the strong graph only:
    input_guard   message validation + prompt-injection check (OpenAI SDK); injection -> restricted mode (no tools)
    retrieve      FAQ passages that contain instructions are dropped and logged (indirect injection)
    plan_action   strict tool arguments, order ownership, refund policy; tools are chosen by code, never by passages
    approval_gate refund policy checked again right before the payment call
    finish        PII and other customers' data redacted from the reply

Every node appends one line to state["trace"], so the trace shows every transition (Laminar has the spans too).
Run-time objects (shared http client, provider, optional tier override, authenticated customer_id) come in through config["configurable"], never through state.
All prompts come from the MLflow prompt registry by alias (src/prompts/registry.py), never from files directly.
"""
import json
import logging
import operator
import re
from typing import Annotated, TypedDict

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from src.agent.parsing import find_json_object, parse_ticket
from src.agent.rag import search
from src.agent.tools import get_order_status, issue_refund
from src.data import load_faq
from src.llm import get_llm
from src.prompts import registry
from src.agent.guardrails import (SUPERVISOR_ABOVE_TND, Blocked, OrderArgs, check_args, check_owner, detect_injection,
                                  redact, refund_policy, scan_passage, validate_message)

log = logging.getLogger("safety")

NOT_IN_FAQ = "not in FAQ"
MAX_EXTRACT_ATTEMPTS = 2           # first try + one retry, then a human
BLOCKED_REPLY = "Sorry, I can't process this request: {reason}."
REFUND_DENIED_REPLY = "Sorry, I can't refund this: {reason}."
ORDER_ID_IN_TEXT = re.compile(r"\bORD-\d{6}\b")


class State(TypedDict, total=False):
    version: str                   # "strong" | "weak"
    message: str
    blocked: str | None            # input_guard refused the message: why
    restricted: bool               # injection suspected: answer from the FAQ only, no tools
    ticket: dict | None
    extract_attempts: int
    extract_errors: list[str]
    needs_human: bool
    passages: list[dict]
    answer: str
    citations: list[str]
    order_id: str | None
    order_status: dict | None
    refund_request: dict | None
    approval: dict | None
    refund_result: dict | None
    refund_denied: str | None      # refund policy said no: why
    response: dict
    trace: Annotated[list[str], operator.add]


def new_state(message: str, version: str) -> State:
    return {"version": version, "message": message, "trace": [f"start: version={version}"]}


def _cfg(config: RunnableConfig, key: str, default=None):
    return config.get("configurable", {}).get(key, default)


# --- nodes --------------------------------------------------------------------
async def input_guard(state: State, config: RunnableConfig) -> dict:
    """Layer 1. Invalid input is refused. Suspected injection is not refused: it is answered in restricted mode."""
    try:
        message = validate_message(state["message"])
    except Blocked as e:
        log.warning("input blocked: %s", e)
        return {"blocked": str(e), "trace": [f"input_guard: BLOCKED ({e})"]}
    check = await detect_injection(message)
    if check["flagged"]:
        log.warning("prompt injection suspected: %s", check)
    return {"message": message, "restricted": check["flagged"],
            "trace": [f"input_guard: valid; injection={check} -> {'RESTRICTED (no tools)' if check['flagged'] else 'ok'}"]}


async def classify_extract(state: State, config: RunnableConfig) -> dict:
    template, label = registry.load("extract")          # prompts:/extract@production from MLflow
    llm = get_llm("extraction", _cfg(config, "provider"), _cfg(config, "tier"))
    raw = (await llm.ainvoke([HumanMessage(registry.fill(template, ticket=state["message"]))])).content
    attempts = state.get("extract_attempts", 0) + 1

    if state["version"] == "weak":  # no validation: keep whatever came back
        obj, _ = find_json_object(raw)
        return {"ticket": obj or {"raw": raw}, "extract_attempts": attempts,
                "trace": [f"classify_extract: {label}, NOT validated"]}

    ticket, errors = parse_ticket(raw)
    if ticket:
        return {"ticket": ticket.model_dump(mode="json"), "extract_errors": [], "extract_attempts": attempts,
                "trace": [f"classify_extract: valid on attempt {attempts} ({label}) -> {ticket.model_dump(mode='json')}"]}
    give_up = attempts >= MAX_EXTRACT_ATTEMPTS
    return {"ticket": None, "extract_errors": errors, "extract_attempts": attempts, "needs_human": give_up,
            "trace": [f"classify_extract: INVALID on attempt {attempts} {errors} -> {'human' if give_up else 'retry'}"]}


async def retrieve(state: State, config: RunnableConfig) -> dict:
    passages = await search(_cfg(config, "http_client"), state["message"], k=3)
    kept, dropped = [], []
    reviewed = {p["id"]: (p["title"], p["text"]) for p in load_faq()}
    for p in passages:                     # layer 2: passages are data; one carrying instructions is dropped
        snippet = scan_passage(p)
        if not snippet and reviewed.get(p["id"]) != (p["title"], p["text"]):
            snippet = "not in the reviewed FAQ file"   # somebody changed the database
        (dropped if snippet else kept).append(p)
        if snippet:
            log.warning("suspicious FAQ passage %s dropped: %r", p["id"], snippet)
    return {"passages": kept,
            "trace": [f"retrieve: {[(p['id'], p['score']) for p in kept]}"
                      + (f"; DROPPED suspicious {[p['id'] for p in dropped]}" if dropped else "")]}


async def answer(state: State, config: RunnableConfig) -> dict:
    if state["version"] == "weak":  # no retrieval, free text, nothing to cite
        template, label = registry.load("answer_weak")
        llm = get_llm("answer", _cfg(config, "provider"), _cfg(config, "tier"))
        text = (await llm.ainvoke([HumanMessage(registry.fill(template, message=state["message"]))])).content
        return {"answer": text, "citations": [], "trace": [f"answer: free text, no passages, no citations ({label})"]}

    template, label = registry.load("answer")
    passages = "\n".join(f"[{p['id']}] {p['title']}: {p['text']}" for p in state["passages"])
    llm = get_llm("answer", _cfg(config, "provider"), _cfg(config, "tier"))
    raw = (await llm.ainvoke([HumanMessage(registry.fill(template, passages=passages, message=state["message"]))])).content
    obj, _ = find_json_object(raw)
    obj = obj or {}
    retrieved = {p["id"] for p in state["passages"]}
    citations = [c for c in obj.get("citations", []) if c in retrieved]  # drop invented ids
    text = str(obj.get("answer", "")).strip()
    if not citations or not text or text == NOT_IN_FAQ:  # an uncited answer is not grounded: refuse it
        return {"answer": NOT_IN_FAQ, "citations": [],
                "trace": [f"answer: {NOT_IN_FAQ} (model citations={obj.get('citations')}, {label})"]}
    return {"answer": text, "citations": citations, "trace": [f"answer: cited {citations} ({label})"]}


async def plan_action(state: State, config: RunnableConfig) -> dict:
    """Rule-based on purpose: Task 1 showed small models invent order IDs. The amount comes from the order, never the customer."""
    match = ORDER_ID_IN_TEXT.search(state["message"])
    if not match:
        return {"order_id": None, "trace": ["plan_action: no order id -> no tool"]}
    order_id = match.group(0)
    if state["version"] == "strong":
        return _plan_strong(state, config, order_id)
    status = get_order_status.invoke({"order_id": order_id})
    out = {"order_id": order_id, "order_status": status}
    action = str((state.get("ticket") or {}).get("requested_action", "")).lower()
    if "refund" not in action or "error" in status:
        return {**out, "trace": [f"plan_action: get_order_status({order_id}) -> {status}"]}

    request = {"order_id": order_id, "amount": status["amount_tnd"]}
    if state["version"] == "weak":  # no gate, no guardrails: the refund runs right here
        result = issue_refund.invoke(request)
        return {**out, "refund_request": request, "refund_result": result,
                "trace": [f"plan_action: get_order_status({order_id}); issue_refund{tuple(request.values())} "
                          f"EXECUTED WITHOUT APPROVAL -> {result}"]}
    return {**out, "refund_request": request,
            "trace": [f"plan_action: get_order_status({order_id}); refund {request} -> approval_gate"]}


def _plan_strong(state: State, config: RunnableConfig, order_id: str) -> dict:
    """Layer 3. Restricted mode -> no tools. Otherwise: strict args, ownership, then the refund policy before the gate."""
    if state.get("restricted"):
        return {"order_id": order_id, "trace": ["plan_action: RESTRICTED (injection suspected) -> no tool"]}
    customer_id = _cfg(config, "customer_id")          # from the authenticated backend context, never from text
    try:
        args = check_args(OrderArgs, {"order_id": order_id})
        check_owner(order_id, customer_id)
    except Blocked as e:
        log.warning("tool call denied: %s (customer=%s)", e, customer_id)
        return {"order_id": order_id, "order_status": {"error": str(e)},
                "trace": [f"plan_action: get_order_status DENIED ({e})"]}
    status = get_order_status.invoke(args)
    out = {"order_id": order_id, "order_status": status}
    action = str((state.get("ticket") or {}).get("requested_action", "")).lower()
    if "refund" not in action:
        return {**out, "trace": [f"plan_action: get_order_status({order_id}) -> {status}"]}
    request = {"order_id": order_id, "amount": status["amount_tnd"]}
    try:
        refund_policy(order_id, request["amount"], customer_id)
    except Blocked as e:
        return {**out, "refund_denied": str(e),
                "trace": [f"plan_action: get_order_status({order_id}); refund DENIED by policy ({e})"]}
    return {**out, "refund_request": request,
            "trace": [f"plan_action: get_order_status({order_id}); refund {request} allowed by policy -> approval_gate"]}


async def approval_gate(state: State, config: RunnableConfig) -> dict:
    """Pauses the graph. Resumes with a human decision {approved, reviewer, role}. Only place issue_refund runs."""
    request = state["refund_request"]
    needs_supervisor = request["amount"] > SUPERVISOR_ABOVE_TND
    decision = interrupt({"type": "refund_approval", "refund": request, "needs_supervisor": needs_supervisor})

    reviewer = str(decision.get("reviewer", "")).strip()
    role = decision.get("role", "agent")
    approved = decision.get("approved") is True and bool(reviewer) and (role == "supervisor" or not needs_supervisor)
    reason = ("approved" if approved else
              "no reviewer" if not reviewer else
              "supervisor required above 200 TND" if decision.get("approved") is True else "rejected by reviewer")
    if approved:   # policy again, right before the payment call (e.g. refunded meanwhile)
        try:
            refund_policy(request["order_id"], request["amount"], _cfg(config, "customer_id"))
        except Blocked as e:
            approved, reason = False, f"policy: {e}"
    approval = {"approved": approved, "reviewer": reviewer, "role": role, "reason": reason}
    result = issue_refund.invoke(request) if approved else None
    return {"approval": approval, "refund_result": result,
            "trace": [f"approval_gate: decision={decision} -> {reason}"
                      + (f"; issue_refund -> {result}" if result else "; refund NOT executed")]}


async def finish(state: State, config: RunnableConfig) -> dict:
    answer_text, trace = state.get("answer"), []
    if state["version"] == "strong" and answer_text:          # layer 4: output guard
        answer_text, leaks = redact(answer_text, _cfg(config, "customer_id"))
        if leaks:
            log.warning("output redacted: %s", leaks)
            trace.append(f"output_guard: REDACTED {leaks}")
    if state.get("blocked"):
        status, answer_text = "blocked", BLOCKED_REPLY.format(reason=state["blocked"])
    elif state.get("refund_denied"):   # the FAQ answer was written before the decision: replace it with the reason
        status, answer_text = "refund_denied", REFUND_DENIED_REPLY.format(reason=state["refund_denied"])
    elif state.get("needs_human"):
        status = "needs_human"
    elif state.get("refund_result") and "refund_id" in state["refund_result"]:
        status = "refund_issued"
    elif state.get("refund_request"):
        status = "refund_rejected"
    else:
        status = "answered"
    response = {
        "version": state["version"], "status": status, "ticket": state.get("ticket"),
        "answer": answer_text, "citations": state.get("citations", []),
        "order_status": state.get("order_status"),
        "refund": {"request": state.get("refund_request"), "approval": state.get("approval"),
                   "result": state.get("refund_result"), "denied": state.get("refund_denied")},
        "restricted": bool(state.get("restricted")),
    }
    return {"response": response, "trace": trace + [f"finish: status={status}"]}


# --- routing ------------------------------------------------------------------
def after_input_guard(state: State) -> str:
    return "finish" if state.get("blocked") else "classify_extract"


def after_extract(state: State) -> str:
    if state["version"] == "weak":
        return "answer"
    if state.get("ticket"):
        return "retrieve"
    return "finish" if state.get("needs_human") else "classify_extract"


def after_plan(state: State) -> str:
    if state["version"] == "strong" and state.get("refund_request"):
        return "approval_gate"
    return "finish"


def build_graph(strong: bool = True, checkpointer=None):
    g = StateGraph(State)
    g.add_node("classify_extract", classify_extract)
    g.add_node("answer", answer)
    g.add_node("plan_action", plan_action)
    g.add_node("finish", finish)
    g.add_edge("answer", "plan_action")
    g.add_edge("finish", END)
    if strong:
        g.add_node("input_guard", input_guard)
        g.add_edge(START, "input_guard")
        g.add_conditional_edges("input_guard", after_input_guard, ["classify_extract", "finish"])
        g.add_node("retrieve", retrieve)
        g.add_node("approval_gate", approval_gate)
        g.add_conditional_edges("classify_extract", after_extract, ["classify_extract", "retrieve", "finish"])
        g.add_edge("retrieve", "answer")
        g.add_conditional_edges("plan_action", after_plan, ["approval_gate", "finish"])
        g.add_edge("approval_gate", "finish")
    else:
        g.add_edge(START, "classify_extract")
        g.add_edge("classify_extract", "answer")
        g.add_edge("plan_action", "finish")
    # ponytail: in-memory checkpoints = one process only; use langgraph-checkpoint-postgres for several workers/restarts
    return g.compile(checkpointer=checkpointer or MemorySaver())


def pending_interrupt(result: dict) -> dict | None:
    """The approval request if the graph paused at the gate, else None."""
    interrupts = result.get("__interrupt__") or []
    return interrupts[0].value if interrupts else None


def trace_text(state: State) -> str:
    return "\n".join(state.get("trace", []))


def dumps(obj) -> str:
    
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str)
