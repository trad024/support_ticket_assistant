# Task 1: Foundations

All data is **synthetic**. Every number below comes from a run file in `reports/runs/` (file name given per item).
Code: `src/foundations.py`, run with `python -m scripts.task1 --provider <groq|ollama>` or `notebooks/01_foundations.ipynb`.

Status: **Ollama runs done. Groq runs pending** (needs `GROQ_API_KEY`). Laminar trace IDs are empty on these runs because `LMNR_PROJECT_API_KEY` was not set yet.

| # | Item | Ollama (`llama3.2:3b`, tool calls `llama3.2:1b`) | Groq |
|---|---|---|---|
| 1 | Tokens EN / FR / Derja (ratio to EN) | 23 / 31 / 30 (1.00 / 1.35 / 1.30) | pending |
| 2 | Context limit | **no error**: truncated silently at about 2,050 tokens | pending |
| 3 | Distinct outputs out of 10 (temp 0 / temp 1.0) | 1 / 10 | pending |
| 4 | Structured output failure share (30 tickets) | **100%** | pending |
| 5 | Tool calls with a wrong argument | 5 of 6 cases | pending |
| 6 | Cost of 1,000 extractions | n/a ($0, local) | pending |

## 1. Tokens
Run: `20261209-005920_task1-tokens-ollama_b0e3a5.json`. Ticket `trio-1` (d048 to d050), the same refund request in three languages.
The chat template adds a fixed 25 tokens, measured with a one-character prompt and subtracted.
French costs 35% more tokens than English, and Tunisian Arabic (Arabic script) costs 30% more. The tokenizer was trained mostly on English, so other languages split into more pieces, which means more cost and less usable context for the same message.

## 2. Context limit
Run: `20261209-010010_task1-context-ollama_063614.json`. The FAQ was doubled on each call:

| FAQ copies | input tokens reported |
|---|---|
| 1 | 964 |
| 2 | 1,893 |
| 4 | 3,751 |
| 8 | 2,050 |
| 16 | 2,050 |

Ollama **never returned an error**. Past its context window (`num_ctx`), it drops the start of the prompt and keeps going, so the counted tokens fall back to about 2,050. This is dangerous for RAG: the instructions or the retrieved passages can disappear without any warning. The brief asks for "the call fails", so the error text comes from the Groq run (pending).

## 3. Sampling
Run: `20261209-010130_task1-sampling-ollama_ae7ab0.json`. Prompt `extract/v1`, ticket d005, 10 runs per setting.
Temperature 0 gave **1** distinct output, and temperature 1.0 gave **10** distinct outputs.
Temperature 0 means greedy decoding. It doesn't guarantee identical outputs across runs, because batching and floating-point order on the GPU can change the logits slightly, and a hosted provider may serve the request on different hardware or with a different batch.

## 4. Structured output
Run: `20261209-074223_task1-structured-ollama_330d32.json`. Prompt `extract/v1` (field names only), 30 dev tickets, validated against `src/agent/schemas.py::Ticket` (`extra="forbid"`).

**Failure share: 30 / 30 = 100%.** Most common causes:

| cause | count | what happened |
|---|---|---|
| `text_around_json` | 30 | "Here is the extracted data in JSON format: …" plus a note after the JSON |
| `enum:category` | 29 | invented labels such as "Order Issue" or "General Inquiry" instead of the 6 allowed values |
| `enum:product` | 29 | "Prepaid SIM" or "4G Box" instead of `mobile_prepaid` or `4g_box` |

Other causes in the same run: `int_parsing:urgency` (28, e.g. "High"), `enum:requested_action` (29), `float_parsing:confidence` (27, e.g. "High"), `invalid_json` (1).
Why: v1 names the fields but never gives the allowed values, the types, or the "JSON only" rule, so the model makes them up. Each cause maps to a one-change fix for Task 2 (output-only rule, list the enums, define urgency as 1 to 4, define confidence as a 0 to 1 number).

## 5. Tool calling
Run: `20261209-010525_task1-tools-ollama_4ca34d.json`. Model `llama3.2:1b` (tier small, step `plan_action`). Each log records the request, the tool calls with their arguments, the tool results and the final answer.

Wrong-argument cases:
- *"Where is my order 170321?"*: the model called `get_order_status(order_id="170321")`, without the `ORD-` prefix. The tool rejected it: `invalid order_id format`.
- *"Can you check the order I placed yesterday?"*: no ID was given, and the model **invented** `ORD-987654`.
- *"Status of ORD-131313 please."*: the model put the JSON schema itself in the arguments (`{"type": "object", "properties": {"order_id": ...}}`) instead of `{"order_id": ...}`. Argument validation rejected the call.

Even when the call was correct (ORD-118902), the final answer said "I don't have access to your order", ignoring the tool result. The 1B model is too small for reliable tool use, which matters for the Task 6 tier choice.

## 6. Cost
Pending Groq. The method is `foundations.cost()`: measure the average input and output tokens of the extraction step on 10 tickets per model, then compute 1,000 × (in × price_in + out × price_out) / 1e6 with the pinned prices in `config/models.yaml` (source: https://console.groq.com/docs/models, checked 2026-12-09).
Models: `openai/gpt-oss-20b` ($0.17 / $0.36 per 1M tokens) and `openai/gpt-oss-120b` ($0.33 / $0.71). `llama-3.1-8b-instant` has no public price ("contact sales").
