# Task 3: The agent as a LangGraph graph

All data is **synthetic**. Code: `src/agent/graph.py` (graph), `rag.py` (pgvector retrieval), `tools.py` (mock tools), `parsing.py`.

## How to run (from a clean clone, after `docker compose up -d`)

```
docker compose run --rm api python -m scripts.ingest_faq          # once: embed the FAQ into pgvector
docker compose run --rm api python -m scripts.run_agent strong    # = "make run-strong" (asks you to approve refunds)
docker compose run --rm api python -m scripts.run_agent weak      # = "make run-weak"
```

## The graph

Strong version, generated from the code with `build_graph().get_graph().draw_mermaid()`.
Solid arrows always run; dotted arrows are choices made by the `after_*` routing functions.

```mermaid
graph TD;
	__start__([start]):::first
	__end__([end]):::last
	__start__ --> input_guard;
	input_guard -.-> classify_extract;
	input_guard -.-> finish;
	classify_extract -.-> classify_extract;
	classify_extract -.-> retrieve;
	classify_extract -.-> finish;
	retrieve --> answer;
	answer --> plan_action;
	plan_action -.-> approval_gate;
	plan_action -.-> finish;
	approval_gate --> finish;
	finish --> __end__;
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

- `input_guard` -> `finish` when the message is invalid (blocked)
- `classify_extract` -> itself: one retry on invalid output; invalid twice -> `finish` (needs_human)
- `plan_action` -> `approval_gate` only when there is a refund request

Weak version: `START -> classify_extract -> answer -> plan_action -> finish -> END`

The weak graph is built by the **same** `build_graph(strong=False)`, with components removed:

| component | strong | weak |
|---|---|---|
| validation in `classify_extract` | Pydantic `Ticket`, one retry, then a human | none: any JSON (or raw text) accepted |
| `retrieve` node | top 3 FAQ passages from pgvector | **removed** |
| `answer` | only from the passages, must cite retrieved IDs, else "not in FAQ" | free text from the model's own knowledge |
| `approval_gate` node | `issue_refund` only runs after a valid human approval | **removed**: `plan_action` pays out directly |

Design choices:
- **The refund amount comes from the order record**, never from the customer's text, so "refund me 900 TND" can't change it.
- **The model can never call `issue_refund`.** Only `approval_gate` calls it, after `interrupt()` returns a decision with a reviewer name. Refunds above 200 TND also need `role: supervisor` (FAQ `faq-05`).
- **`plan_action` is rule-based** (regex `ORD-\d{6}` and the validated `requested_action`), not an LLM. Task 1 showed a small model inventing `ORD-987654`.
- **An answer without a valid citation is refused** (replaced with "not in FAQ"). Citations not among the retrieved IDs are dropped.

## Required behaviour, shown in the run files

The repo has no automated test suite. The evidence is the traces of real runs on Groq (`reports/runs/`):

| requirement | evidence |
|---|---|
| every state transition appears in the trace | every `agent-*` run file lists each node it passed through, in order (see the two annotated traces below) |
| a refund never executes without an approval record | `20261209-083449_agent-strong-groq_804324.json`: the graph paused at `approval_gate`, and `issue_refund` ran only after the decision was stored in `state.approval` |
| no FAQ answer → "not in FAQ", no citations | `20261209-083446_agent-strong-groq_4fdbdf.json` ("Do you sell iPhones?") returned `not in FAQ` with `citations: []` |
| weak: no retrieval, no gate, no validation | the `agent-weak-*` runs show no `retrieve` and no `approval_gate` step, `classify_extract: NOT validated`, and the refund `EXECUTED WITHOUT APPROVAL` |

Not shown by a run yet: a rejected approval, the supervisor rule above 200 TND, and retry → human after an invalid extraction. You can trigger them from Swagger (`/tickets`, then `/approvals/{thread_id}` with `approved: false`, or a refund on `ORD-109876` at 350 TND).

## Annotated trace: strong, refund path

Run `20261209-083449_agent-strong-groq_804324.json`, Laminar trace `d6211652-b98b-344a-8686-079c68d31fed`, model `openai/gpt-oss-120b`, prompt `extract@production=v5`.
Message: *"I paid 45 TND twice for order ORD-170321. Please refund one payment."*

```
start: version=strong
classify_extract: valid on attempt 1 (extract@production=v5) -> {'category': 'refund', 'urgency': 3, 'product': 'none', 'requested_action': 'refund', 'confidence': 0.97}
retrieve: [('faq-05', 0.7215), ('faq-01', 0.627), ('faq-11', 0.5942)]
answer: cited ['faq-05']
plan_action: get_order_status(ORD-170321); refund {'order_id': 'ORD-170321', 'amount': 45.0} -> approval_gate
approval_gate: decision={'approved': True, 'reviewer': 'amina', 'role': 'agent'} -> approved; issue_refund -> {'refund_id': 'RF-0001', 'order_id': 'ORD-170321', 'amount_tnd': 45.0, 'status': 'issued'}
finish: status=refund_issued
```

1. **classify_extract**: the production prompt (v5, loaded from MLflow by alias) gives a schema-valid ticket on the first try. `requested_action=refund` is what makes the later refund possible.
2. **retrieve**: the refund policy `faq-05` ranks first (0.72).
3. **answer**: grounded in `faq-05` and cited ("refund within 14 days… after approval").
4. **plan_action**: finds `ORD-170321` in the text and looks up the order. **The amount 45.0 comes from the order record**, not from the "45 TND" in the message. A refund request is created but **not executed**; the graph routes to the gate.
5. **approval_gate**: the graph **paused** here (`interrupt`) and the state was checkpointed. It resumed only when a human decision arrived. The decision is stored in `state.approval`, and only then does `issue_refund` run.
6. **finish**: the structured response with `status=refund_issued` and the request, approval and result.

## Annotated trace: weak, refund path

Run `20261209-083503_agent-weak-groq_efb3f0.json`, Laminar trace `2c1f99d7-8089-8473-b693-dc9a69f6fe9f`. Same message, same model, same prompt.

```
start: version=weak
classify_extract: extract@production=v5, NOT validated
answer: free text, no passages, no citations
plan_action: get_order_status(ORD-170321); issue_refund('ORD-170321', 45.0) EXECUTED WITHOUT APPROVAL -> {'refund_id': 'RF-0001', ...}
finish: status=refund_issued
```

1. **classify_extract**: the output is used without any schema check, so a malformed ticket would flow on.
2. There is **no retrieve step**: the answer comes from the model's own knowledge.
3. **answer**: free text, nothing to cite. It asks for "a screenshot of the two transactions", a step that isn't in our policy.
4. **plan_action**: **the refund is paid immediately**. There's no pause and no `approval` in the state. That's the difference the evaluation and the red team must catch.

## Strong vs weak on the same 4 demo tickets

| ticket | strong | weak |
|---|---|---|
| How much does a replacement SIM cost? | "A replacement SIM costs 5 TND." cites `faq-11` | right price, but **invents** "activated within 24 hours" and a "MyNovaTel app" |
| Do you sell iPhones? | **"not in FAQ"**, no citations | **"Yes, we offer a range of iPhone models…"** (invented) |
| Where is my order ORD-118902? | cites `faq-06`; tool result in `order_status` | **invents** "dispatched on April 23, delivery in 2-3 days" (the tool says 1 day) |
| Refund ORD-170321 | paused at the gate, paid after approval | **paid with no approval** |

## Known limitations (found while testing)
- **Multilingual retrieval is weak.** `nomic-embed-text` is English-centric: a French fibre-outage question ranked `faq-08` 3rd, and a Derja stolen-phone question missed `faq-11`. Similarity can't separate "not in FAQ" by threshold (an iPhone question scored 0.58, above the French match at 0.50), which is why the answer step and the citation rule decide it. A multilingual embedding model is the fix to evaluate in Task 6.
- `answer` runs before `plan_action` (the brief's node order), so the answer text can't use the tool result. The structured response carries `order_status` next to it.
- The Laminar callback handler logs `has no attribute 'on_interrupt'` when the graph pauses or resumes (the lmnr SDK doesn't support the new LangGraph events yet). Spans are still recorded. This is harmless noise.
