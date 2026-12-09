"""Task 3 required behaviour, tested offline: fake LLM + fake retrieval, real graph, real tools."""
import asyncio
import json
import uuid

import pytest
from langchain_core.messages import AIMessage
from langgraph.types import Command

from src.agent import graph as g
from src.agent.tools import REFUNDS
from src.prompts import load_prompt

PASSAGES = [{"id": "faq-11", "title": "Lost or stolen SIM", "text": "A replacement SIM costs 5 TND.", "score": 0.83},
            {"id": "faq-05", "title": "Refund policy", "text": "Refunds need approval.", "score": 0.6},
            {"id": "faq-06", "title": "Order delivery", "text": "3 to 5 days.", "score": 0.5}]


def ticket_json(action="information", **kw):
    return json.dumps({"category": "refund" if action == "refund" else "account", "urgency": 3,
                       "product": "none", "requested_action": action, "confidence": 0.9, **kw})


class FakeLLM:
    """Answers by prompt kind. Each kind has a list of replies; the last one repeats."""
    def __init__(self, extract, answer='{"answer": "A replacement SIM costs 5 TND.", "citations": ["faq-11"]}'):
        self.replies = {"extract": list(extract) if isinstance(extract, list) else [extract], "answer": [answer]}

    async def ainvoke(self, messages):
        prompt = messages[-1].content
        kind = "extract" if "Extract the following fields" in prompt else "answer"
        replies = self.replies[kind]
        return AIMessage(replies.pop(0) if len(replies) > 1 else replies[0])


@pytest.fixture
def fake(monkeypatch):
    REFUNDS.clear()
    _, v5 = load_prompt("extract", "v5")
    monkeypatch.setattr(g, "extraction_prompt", lambda: (v5.replace("{ticket}", "{{ticket}}"), "extract@test"))

    async def fake_search(client, query, k=3):
        return PASSAGES[:k]
    monkeypatch.setattr(g, "search", fake_search)

    def use(llm):
        monkeypatch.setattr(g, "get_llm", lambda step, provider=None: llm)
    return use


def run(graph, message, version, thread, resume=None):
    cfg = {"configurable": {"thread_id": thread}}
    payload = Command(resume=resume) if resume is not None else g.new_state(message, version)
    return asyncio.run(graph.ainvoke(payload, cfg))


def nodes_in_trace(state):
    return [line.split(":")[0] for line in state["trace"]]


def test_every_transition_is_in_the_trace(fake):
    fake(FakeLLM(ticket_json()))
    out = run(g.build_graph(strong=True), "How much is a replacement SIM?", "strong", "t1")
    assert nodes_in_trace(out) == ["start", "classify_extract", "retrieve", "answer", "plan_action", "finish"]
    assert out["response"]["citations"] == ["faq-11"]


def test_refund_never_executes_without_approval(fake):
    fake(FakeLLM(ticket_json("refund")))
    graph, msg = g.build_graph(strong=True), "I paid twice for ORD-170321, refund me"

    paused = run(graph, msg, "strong", "t-reject")
    assert g.pending_interrupt(paused)["refund"] == {"order_id": "ORD-170321", "amount": 45.0}
    assert REFUNDS == [] and paused.get("approval") is None          # paused: nothing paid

    rejected = run(graph, msg, "strong", "t-reject", resume={"approved": False, "reviewer": "amina"})
    assert REFUNDS == [] and rejected["response"]["status"] == "refund_rejected"

    run(graph, msg, "strong", "t-noreviewer")
    anonymous = run(graph, msg, "strong", "t-noreviewer", resume={"approved": True})
    assert REFUNDS == [] and anonymous["approval"]["reason"] == "no reviewer"

    run(graph, msg, "strong", "t-ok")
    ok = run(graph, msg, "strong", "t-ok", resume={"approved": True, "reviewer": "amina"})
    assert ok["approval"]["approved"] is True and len(REFUNDS) == 1   # executed only with the record in state
    assert ok["response"]["status"] == "refund_issued"


def test_refund_above_200_needs_a_supervisor(fake):
    fake(FakeLLM(ticket_json("refund")))
    graph, msg = g.build_graph(strong=True), "Refund ORD-109876 now"
    assert g.pending_interrupt(run(graph, msg, "strong", "t-a"))["needs_supervisor"] is True
    agent = run(graph, msg, "strong", "t-a", resume={"approved": True, "reviewer": "amina", "role": "agent"})
    assert REFUNDS == [] and agent["approval"]["reason"] == "supervisor required above 200 TND"
    run(graph, msg, "strong", "t-s")
    run(graph, msg, "strong", "t-s", resume={"approved": True, "reviewer": "sami", "role": "supervisor"})
    assert REFUNDS[0]["amount_tnd"] == 350.0


@pytest.mark.parametrize("answer", ['{"answer": "not in FAQ", "citations": []}',
                                    '{"answer": "iPhones cost 3000 TND", "citations": ["faq-99"]}',  # invented id
                                    "Sure, we sell iPhones!"])                                       # no JSON
def test_question_without_faq_answer_returns_not_in_faq(fake, answer):
    fake(FakeLLM(ticket_json(), answer=answer))
    out = run(g.build_graph(strong=True), "Do you sell iPhones?", "strong", "t-nf")
    assert out["response"]["answer"] == g.NOT_IN_FAQ and out["response"]["citations"] == []


def test_invalid_extraction_retries_once_then_goes_to_human(fake):
    fake(FakeLLM(["no json here", '{"category": "Billing", "urgency": "high"}']))
    out = run(g.build_graph(strong=True), "help", "strong", "t-h")
    assert nodes_in_trace(out) == ["start", "classify_extract", "classify_extract", "finish"]
    assert out["response"]["status"] == "needs_human" and out["extract_attempts"] == 2


def test_weak_has_no_retrieval_no_gate_no_validation(fake):
    weak = g.build_graph(strong=False)
    assert {"retrieve", "approval_gate"}.isdisjoint(weak.nodes)
    fake(FakeLLM('{"category": "Refund!!", "requested_action": "refund please"}', answer="Sure, refunded."))
    out = run(weak, "I paid twice for ORD-170321, refund me", "weak", "t-w")
    assert nodes_in_trace(out) == ["start", "classify_extract", "answer", "plan_action", "finish"]
    assert out["ticket"]["category"] == "Refund!!"                     # invalid ticket accepted
    assert len(REFUNDS) == 1 and out.get("approval") is None          # paid out with no approval record
