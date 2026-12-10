"""Business logic behind the API. Routes stay thin; this class owns the graphs and the shared client."""
import asyncio
import uuid

import httpx
from langgraph.types import Command

from src.agent import graph as agent
from src.agent.guardrails import redact


class ThreadNotFound(KeyError):
    pass


class AgentService:
    def __init__(self, client: httpx.AsyncClient, provider: str):
        self.client = client
        self.provider = provider
        self.graphs = {"strong": agent.build_graph(strong=True), "weak": agent.build_graph(strong=False)}
        self.threads: dict[str, tuple[str, str]] = {}   # thread_id -> (version, customer_id)
        # ponytail: one lock for all approvals; per-thread locks if approval traffic ever matters
        self._approval_lock = asyncio.Lock()

    def _cfg(self, thread_id: str | None = None, customer_id: str | None = None) -> dict:
        return {"configurable": {"thread_id": thread_id or str(uuid.uuid4()), "customer_id": customer_id,
                                 "http_client": self.client, "provider": self.provider}}

    async def extract(self, text: str) -> dict:
        """One validated extraction (no retry), reusing the graph node."""
        out = await agent.classify_extract(agent.new_state(text, "strong"), self._cfg())
        return {"valid": out["ticket"] is not None, "ticket": out["ticket"], "errors": out["extract_errors"]}

    async def ask(self, question: str) -> dict:
        """FAQ only, no tools. Same guardrails as /tickets: input checks, passage scan, output redaction.
        Anonymous (no customer id), so any order id in a reply counts as someone else's and is redacted."""
        cfg = self._cfg()
        state = agent.new_state(question, "strong")
        guard = await agent.input_guard(state, cfg)
        trace = guard["trace"]
        if guard.get("blocked"):
            return {"status": "blocked", "answer": agent.BLOCKED_REPLY.format(reason=guard["blocked"]),
                    "citations": [], "passages": [], "restricted": False, "trace": trace}
        state = {**state, "message": guard["message"]}
        retrieved = await agent.retrieve(state, cfg)                # suspicious passages dropped
        out = await agent.answer({**state, **retrieved}, cfg)
        answer, leaks = redact(out["answer"], None)
        trace += retrieved["trace"] + out["trace"] + ([f"output_guard: REDACTED {leaks}"] if leaks else [])
        return {"status": "answered", "answer": answer, "citations": out["citations"],
                "passages": retrieved["passages"], "restricted": guard["restricted"], "trace": trace}

    async def process_ticket(self, message: str, version: str, customer_id: str) -> dict:
        thread_id = str(uuid.uuid4())
        self.threads[thread_id] = (version, customer_id)
        out = await self.graphs[version].ainvoke(agent.new_state(message, version), self._cfg(thread_id, customer_id))
        return self._result(thread_id, out)

    async def approve(self, thread_id: str, decision: dict) -> dict:
        """Idempotent: once a thread has finished, repeating the call returns the stored result, never pays twice."""
        if thread_id not in self.threads:
            raise ThreadNotFound(thread_id)
        version, customer_id = self.threads[thread_id]
        graph, cfg = self.graphs[version], self._cfg(thread_id, customer_id)
        async with self._approval_lock:
            snapshot = await graph.aget_state(cfg)
            if not snapshot.next:                          # already finished: no second resume
                return self._result(thread_id, snapshot.values)
            out = await graph.ainvoke(Command(resume=decision), cfg)
        return self._result(thread_id, out)

    @staticmethod
    def _result(thread_id: str, out: dict) -> dict:
        request = agent.pending_interrupt(out)
        status = "pending_approval" if request else out["response"]["status"]
        return {"thread_id": thread_id, "status": status, "approval_request": request,
                "response": None if request else out["response"], "trace": out.get("trace", [])}
