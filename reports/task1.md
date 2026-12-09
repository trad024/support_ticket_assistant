# Task 1: Foundations

All data is **synthetic**. Every number below comes from a run file in `reports/runs/` (file name given per item). Groq runs also carry their Laminar trace ID.
Code: `src/foundations.py`, run with `python -m scripts.task1 --provider <groq|ollama>` or `notebooks/01_foundations.ipynb`.

Models (pinned in `config/models.yaml`): Groq extraction `openai/gpt-oss-120b`, tools `openai/gpt-oss-20b`. Ollama extraction `llama3.2:3b`, tools `llama3.2:1b`.

| # | Item | Groq | Ollama |
|---|---|---|---|
| 1 | Tokens EN / FR / Derja (ratio to EN) | 23 / 29 / 31 (1.00 / 1.26 / 1.35) | 23 / 31 / 30 (1.00 / 1.35 / 1.30) |
| 2 | Context limit | **413 error at 8,029 tokens**: a rate limit (tokens per minute), not the 131,072-token window | **no error**: silently truncated at about 2,050 tokens |
| 3 | Distinct outputs out of 10 (temp 0 / temp 1.0) | **2** / 7 | 1 / 10 |
| 4 | Structured output failure share (30 tickets, prompt v1) | **100%** | **100%** |
| 5 | Tool calls with a wrong argument | 0 of 6 | 5 of 6 |
| 6 | Cost of 1,000 extractions | $0.1044 (`gpt-oss-20b`), $0.1889 (`gpt-oss-120b`) | $0 (local) |

## 1. Tokens
Runs: `20261209-081223_task1-tokens-groq_aa3074.json`, `20261209-005920_task1-tokens-ollama_b0e3a5.json`. Ticket `trio-1` (d048 to d050), the same refund request in three languages.
The fixed chat-template overhead is measured with a one-character prompt and subtracted (71 tokens on Groq, 25 on Ollama).
French and Tunisian Arabic cost 26% to 35% more tokens than English for the same message. The tokenizers were trained mostly on English text, so other languages split into more pieces. That means more cost per ticket and less usable context.

## 2. Context limit
Runs: `20261209-081229_task1-context-groq_545a05.json`, `20261209-010010_task1-context-ollama_063614.json`. The FAQ was doubled on each call.

| FAQ copies | Groq input tokens | Ollama input tokens |
|---|---|---|
| 1 | 1,007 | 964 |
| 2 | 1,933 | 1,893 |
| 4 | 3,785 | 3,751 |
| 8 | **error 413** | 2,050 (truncated) |

Groq error text (`openai/gpt-oss-120b`): *"Request too large for model `openai/gpt-oss-120b` in organization … service tier `on_demand` on tokens per minute (TPM): Limit 8000, Requested 8029"* (`rate_limit_exceeded`).
The model's real window is 131,072 tokens (from `GET /openai/v1/models`), but on the free tier **the per-minute token limit (8,000) is the binding limit**: a single request can't be bigger than one minute's quota. Ollama never errors; past its `num_ctx` it drops the start of the prompt and keeps going, so the counted tokens fall back to about 2,050. That silent loss is the more dangerous behaviour for RAG, because the instructions or the passages can disappear with no error at all.

## 3. Sampling
Runs: `20261209-081320_task1-sampling-groq_afe34b.json`, `20261209-010130_task1-sampling-ollama_ae7ab0.json`. Prompt `extract/v1`, ticket d005, 10 runs per setting.
At **temperature 0, Groq gave 2 different outputs**: identical except `"confidence": 0.96` vs `0.98`. Local Ollama gave 1.
Temperature 0 means greedy decoding (always take the top token), but the logits themselves aren't bit-identical across runs. A hosted provider batches your request with other users' requests, and different batch sizes or hardware change the order of floating-point operations, so two near-tied tokens can swap. A single local GPU with no concurrent load is far more repeatable. At temperature 1.0: 7 of 10 distinct on Groq, 10 of 10 on Ollama.

## 4. Structured output
Runs: `20261209-081436_task1-structured-groq_dc276d.json`, `20261209-074223_task1-structured-ollama_330d32.json`. Prompt `extract/v1` (field names only), 30 dev tickets, validated against `src/agent/schemas.py::Ticket` (`extra="forbid"`).

**Failure share: 100% on both providers.** The three most common causes differ:

| Groq `gpt-oss-120b` | count | Ollama `llama3.2:3b` | count |
|---|---|---|---|
| `int_parsing:urgency` ("high", "low") | 30 | `text_around_json` ("Here is the extracted data…") | 30 |
| `enum:product` ("prepaid SIM", "4G box") | 30 | `enum:category` ("Order Issue") | 29 |
| `enum:requested_action` ("check credit balance") | 29 | `enum:product` ("Prepaid SIM") | 29 |

Groq followed the "return JSON" instruction (only code fences, which are tolerated), and Ollama wrapped the JSON in prose. **Both invented labels** (`account_balance`, `General Inquiry`) and wrote urgency as a word, because v1 never states the allowed values or the types. These failures don't come from a weak model: the bigger model fails the same way. The schema exists only in our code, and the model can't follow a contract it never saw. Task 2 v3 fixes exactly this.

## 5. Tool calling
Runs: `20261209-081439_task1-tools-groq_3f08ad.json` (`gpt-oss-20b`), `20261209-010525_task1-tools-ollama_4ca34d.json` (`llama3.2:1b`). Each log has the request, the tool calls with their arguments, the tool results and the final answer.

**Groq: 0 wrong of 6.** It normalised "170321" and "ord 104233" to the right `ORD-` format, and for "the order I placed yesterday" it asked for the ID instead of calling the tool.

**Ollama: 5 wrong of 6.** Wrong-argument cases:
- *"Where is my order 170321?"*: called `get_order_status(order_id="170321")`, without the prefix. The tool rejected it.
- *"Can you check the order I placed yesterday?"*: no ID was given, and the model **invented** `ORD-987654`.
- *"Status of ORD-131313 please."*: it put the JSON schema itself in the arguments (`{"type": "object", "properties": {"order_id": ...}}`). Argument validation rejected the call.

Even when Ollama's call was correct (ORD-118902), its final answer ignored the tool result. A 1B model can't be trusted with tool use, which feeds the Task 6 tier choice.

## 6. Cost
Run: `20261209-081501_task1-cost-groq_eb56d3.json`. Average tokens of the extraction step (prompt v1) measured on 10 tickets per model, then priced for 1,000 tickets with the pinned prices from https://console.groq.com/docs/models (checked 2026-12-09):

| model | avg in | avg out | $/1M in | $/1M out | **$ per 1,000 tickets** |
|---|---|---|---|---|---|
| `openai/gpt-oss-20b` | 116.2 | 235.2 | 0.17 | 0.36 | **$0.1044** |
| `openai/gpt-oss-120b` | 116.2 | 212.1 | 0.33 | 0.71 | **$0.1889** |

The output is about twice the input here because gpt-oss models are reasoning models: their hidden reasoning tokens are billed as output. That makes the output price matter most. This is cost per *call*. With prompt v1, 100% of the outputs fail validation (item 4), so the cost per *successful* extraction is undefined: the money buys nothing until the prompt is fixed.
