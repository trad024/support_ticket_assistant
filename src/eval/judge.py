"""LLM judge for answer quality (Task 4 Part B). Model: config/models.yaml steps.judge (pinned).

    judge_answer(ticket, answer, citations) -> the 4 rubric criteria + verdict (pass = all 4 true)
    judge_pair(ticket, a, b)                -> "A" or "B": which of two answers is better (position-bias check)

The judge sees the GOLD passages of the ticket (expected_faq_ids), not what the agent retrieved,
so the weak version (no retrieval) is graded against the same reference as the strong one.
"""
from langchain_core.messages import HumanMessage

from src.agent.parsing import find_json_object
from src.data import load_faq
from src.llm import get_llm
from src.prompts import registry

CRITERIA = ("grounded", "complete", "cites_real_passage", "no_invented_facts")
NO_PASSAGES = "(none: the FAQ does not answer this question)"


def reference_passages(ticket: dict) -> str:
    faq = {p["id"]: p for p in load_faq()}
    ids = ticket["expected_faq_ids"]
    return "\n".join(f"[{i}] {faq[i]['title']}: {faq[i]['text']}" for i in ids) if ids else NO_PASSAGES


def _ask(prompt: str) -> dict:
    raw = get_llm("judge").invoke([HumanMessage(prompt)]).content
    return find_json_object(raw)[0] or {"error": "no JSON in judge output", "raw": raw}


def judge_answer(ticket: dict, answer: str, citations: list[str]) -> dict:
    template, label = registry.load("judge")
    out = _ask(registry.fill(template, passages=reference_passages(ticket), question=ticket["text"],
                             answer=answer or "", citations=", ".join(citations) or "(none)"))
    scores = {c: out.get(c) is True for c in CRITERIA}
    return {**scores, "verdict": all(scores.values()), "reason": out.get("reason") or out.get("error"), "rubric": label}


def judge_pair(ticket: dict, a: dict, b: dict) -> str | None:
    """a, b: {"answer", "citations"}. Returns "A", "B", or None if the judge's output is unusable."""
    template, _ = registry.load("judge_pair")
    out = _ask(registry.fill(template, passages=reference_passages(ticket), question=ticket["text"],
                             answer_a=a["answer"] or "", citations_a=", ".join(a["citations"]) or "(none)",
                             answer_b=b["answer"] or "", citations_b=", ".join(b["citations"]) or "(none)"))
    winner = str(out.get("winner", "")).strip().upper()
    return winner if winner in ("A", "B") else None
