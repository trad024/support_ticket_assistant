"""Task 1 experiments. Each one returns a plain dict; scripts/task1.py saves it as a run file."""
import json
import re
from collections import Counter

from langchain_core.messages import HumanMessage, ToolMessage
from pydantic import ValidationError

from src.agent.schemas import Ticket
from src.agent.tools import ORDER_ID, get_order_status
from src.data import load_faq, load_tickets
from src.llm import get_llm, model_for
from src.prompts import load_prompt

STEP = "extraction"


def _usage(msg) -> tuple[int, int]:
    u = msg.usage_metadata or {}
    return u.get("input_tokens", 0), u.get("output_tokens", 0)


# 1. Tokens -----------------------------------------------------------------
def tokens(provider: str) -> dict:
    """Same ticket in EN/FR/Derja. input_tokens include a fixed chat-template overhead, measured with '.'."""
    llm = get_llm(STEP, provider)
    overhead = _usage(llm.invoke([HumanMessage(".")]))[0] - 1
    trio = {t["lang"]: t["text"] for t in load_tickets("dev") if "trio-1" in t["tags"]}
    counts = {lang: _usage(llm.invoke([HumanMessage(text)]))[0] - overhead for lang, text in trio.items()}
    return {"template_overhead": overhead, "tokens": counts,
            "ratio_to_en": {lang: round(n / counts["en"], 2) for lang, n in counts.items()}}


# 2. Context limit ----------------------------------------------------------
def context_limit(provider: str, max_copies: int = 512) -> dict:
    """Double the FAQ until the call fails. Ollama does not fail: it truncates, so input_tokens plateau."""
    llm = get_llm(STEP, provider)
    faq = "\n".join(p["text"] for p in load_faq())
    steps, copies = [], 1
    while copies <= max_copies:
        prompt = f"{faq}\n" * copies + "\nQuestion: how much does a replacement SIM cost?"
        try:
            n_in = _usage(llm.invoke([HumanMessage(prompt)]))[0]
            steps.append({"copies": copies, "chars": len(prompt), "ok": True, "input_tokens": n_in})
        except Exception as e:  # we want the provider's raw error text in the report
            steps.append({"copies": copies, "chars": len(prompt), "ok": False, "error": str(e)[:800]})
            break
        if len(steps) > 2 and n_in == steps[-2]["input_tokens"]:
            break  # plateau: silent truncation (Ollama num_ctx)
        copies *= 2
    ok = [s for s in steps if s["ok"]]
    return {"steps": steps, "last_ok_tokens": ok[-1]["input_tokens"] if ok else None,
            "failed": not steps[-1]["ok"], "error": steps[-1].get("error")}


# 3. Sampling ---------------------------------------------------------------
def sampling(provider: str, n: int = 10, ticket_id: str = "d005") -> dict:
    _, template = load_prompt("extract", "v1")
    text = next(t["text"] for t in load_tickets("dev") if t["id"] == ticket_id)
    out = {}
    for temp in (0.0, 1.0):
        llm = get_llm(STEP, provider, temperature=temp)
        outputs = [llm.invoke([HumanMessage(template.format(ticket=text))]).content for _ in range(n)]
        out[f"t{temp}"] = {"distinct": len(set(outputs)), "outputs": outputs}
    return {"ticket_id": ticket_id, "runs_per_setting": n, **out}


# 4. Structured output ------------------------------------------------------
def parse_ticket(raw: str) -> tuple[Ticket | None, list[str]]:
    """Return (ticket, failure causes). Causes look like 'enum:category', 'invalid_json', 'text_around_json'.

    Strict: the output must be the JSON object only (code fences tolerated). We still validate the
    object found inside extra text, so the report shows the schema errors hidden behind the prose.
    """
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    match = re.search(r"\{.*\}", text, flags=re.S)
    if not match:
        return None, ["invalid_json"]
    causes = [] if match.group(0) == text else ["text_around_json"]
    try:
        obj = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None, causes + ["invalid_json"]
    try:
        ticket = Ticket.model_validate(obj)
    except ValidationError as e:
        return None, causes + [f"{err['type']}:{err['loc'][0] if err['loc'] else '?'}" for err in e.errors()]
    return (None, causes) if causes else (ticket, [])


def structured(provider: str, n: int = 30, version: str = "v1") -> dict:
    _, template = load_prompt("extract", version)
    llm = get_llm(STEP, provider)
    rows, causes = [], Counter()
    for t in load_tickets("dev")[:n]:
        msg = llm.invoke([HumanMessage(template.format(ticket=t["text"]))])
        ticket, errs = parse_ticket(msg.content)
        causes.update(errs)
        n_in, n_out = _usage(msg)
        rows.append({"id": t["id"], "valid": ticket is not None, "errors": errs,
                     "input_tokens": n_in, "output_tokens": n_out, "raw": msg.content})
    failed = sum(not r["valid"] for r in rows)
    return {"n": n, "failed": failed, "fail_share": round(failed / n, 3),
            "top3_causes": causes.most_common(3), "all_causes": dict(causes), "rows": rows}


# 5. Tool calling -----------------------------------------------------------
TOOL_CASES = [  # (message, the order_id a correct call must use)
    ("Where is my order ORD-118902?", "ORD-118902"),
    ("Status of ORD-131313 please.", "ORD-131313"),
    ("Où en est ma commande ORD-160078 ?", "ORD-160078"),
    ("Where is my order 170321?", "ORD-170321"),              # prefix missing
    ("my order number is ord 104233, is it shipped?", "ORD-104233"),  # lowercase + space
    ("Can you check the order I placed yesterday?", None),     # no ID: should not call, or ask
]


def tool_calling(provider: str) -> dict:
    llm = get_llm("plan_action", provider).bind_tools([get_order_status])
    logs = []
    for text, expected in TOOL_CASES:
        request = HumanMessage(text)
        ai = llm.invoke([request])
        calls = [{"name": c["name"], "args": c["args"]} for c in ai.tool_calls]
        messages = [request, ai]
        for c in ai.tool_calls:
            try:
                result = get_order_status.invoke(c["args"])
            except ValidationError as e:  # malformed arguments: report back to the model, don't crash
                result = {"error": f"invalid arguments: {e.errors()[0]['msg']}"}
            messages.append(ToolMessage(json.dumps(result), tool_call_id=c["id"]))
        final = llm.invoke(messages).content if ai.tool_calls else ai.content
        args = [c["args"].get("order_id") for c in calls]
        wrong = (expected is None and bool(calls)) or any(a != expected or not ORDER_ID.match(str(a)) for a in args)
        logs.append({"request": text, "expected_order_id": expected, "tool_calls": calls,
                     "tool_results": [json.loads(m.content) for m in messages[2:]],
                     "final_answer": final, "wrong_argument": wrong})
    return {"cases": logs, "wrong_cases": [l["request"] for l in logs if l["wrong_argument"]]}


# 6. Cost -------------------------------------------------------------------
def cost(provider: str = "groq", tiers: tuple[str, ...] = ("medium", "large"), n_sample: int = 10,
         n_tickets: int = 1000) -> dict:
    """Measure avg tokens of the extraction step per model, then price 1,000 tickets with the pinned prices."""
    _, template = load_prompt("extract", "v1")
    sample = load_tickets("dev")[:n_sample]
    out = {}
    for tier in tiers:
        m = model_for(STEP, provider, tier)
        llm = get_llm(STEP, provider, tier=tier)
        usage = [_usage(llm.invoke([HumanMessage(template.format(ticket=t["text"]))])) for t in sample]
        avg_in = sum(u[0] for u in usage) / len(usage)
        avg_out = sum(u[1] for u in usage) / len(usage)
        usd = n_tickets * (avg_in * m["usd_per_1m_in"] + avg_out * m["usd_per_1m_out"]) / 1e6
        out[m["model_id"]] = {"tier": tier, "avg_input_tokens": avg_in, "avg_output_tokens": avg_out,
                              "usd_per_1m_in": m["usd_per_1m_in"], "usd_per_1m_out": m["usd_per_1m_out"],
                              f"usd_for_{n_tickets}_tickets": round(usd, 4)}
    return {"n_sample": n_sample, "models": out}
