# Support Ticket Assistant

Support ticket assistant for a **fictional** Tunisian telecom operator. All data in this repo is **synthetic**.

It answers FAQ questions (RAG over pgvector), extracts ticket fields into a strict schema, and acts through two tools (`get_order_status`, `issue_refund`, where refunds need human approval).

## Stack

FastAPI · LangGraph · Groq + Ollama · PostgreSQL/pgvector · MLflow (prompt registry + runs) · Laminar (traces) · Docker Compose

## Agent graph (strong version)

![Agent graph](reports/graph_strong.png)

Solid arrow = fixed edge, dotted arrow = conditional edge. `approval_gate` pauses with `interrupt()` until staff decide.
Regenerate the Mermaid source with `docker compose run --rm --no-deps api python -m scripts.draw_graph` (writes `reports/graph.md`).

## Run from a clean clone

Prerequisites: Docker Desktop, and Laminar running locally (its own compose, network `lmnr_default`).

```bash
cp .env.example .env          # then fill GROQ_API_KEY and LMNR_PROJECT_API_KEY
docker compose up -d --build
docker compose exec ollama ollama pull llama3.2:1b    # repeat for every ollama model in config/models.yaml
```

| Service | URL |
|---|---|
| API (Swagger) | http://localhost:8080/docs |
| MLflow | http://localhost:5000 |
| Laminar | http://localhost:5667 |

Run a script or the tests inside the api image:

```bash
docker compose run --rm api python -m scripts.ingest_faq    # once: embed the FAQ into pgvector
docker compose run --rm api python -m scripts.run_agent strong   # Task 3 "run-strong" (asks you to approve refunds)
docker compose run --rm api python -m scripts.run_agent weak     # Task 3 "run-weak"
docker compose run --rm api python -m scripts.task1 --provider groq
docker compose run --rm api python -m scripts.task2 --provider groq
docker compose run --rm api python -m scripts.task4 suite --version strong --split dev   # Task 4 eval suite (MLflow: task4-eval)
docker compose run --rm api python -m scripts.task4 regress                              # regression gate, exit 1 on failure
docker compose run --rm api python -m src.redteam.run strong                             # Task 5 red team (or: weak)
docker compose run --rm api python -m src.redteam.canary                                 # Task 5 canary rollback drill
docker compose run --rm api python -m src.eval.replay                                     # Task 6: extraction on two models
docker compose run --rm api python -m src.watch.watch <old.json> <new.json>              # Task 6: currency watcher
```

`make run-strong`, `make run-weak` and `make eval` are aliases for these (see `Makefile`).

## Prompts (MLflow prompt registry)

Every folder in `src/prompts/` is a prompt (`extract`, `answer`, `answer_weak`); each `vN.txt` is an immutable version with a `# change:` header.
The agent loads them only from MLflow by alias (`prompts:/<name>@production`, aliases in `config/models.yaml`).

- **Add a version:** create `src/prompts/<name>/vN+1.txt`, then restart the api (`docker compose restart api`): it registers new files at startup. Or run `python -m scripts.register_prompts`.
- **Promote it:** `docker compose run --rm api python -m scripts.register_prompts --promote <name> vN`, then restart the api.
- **Edited a registered file?** The sync refuses it: add a new version instead.
- UI: http://localhost:5000, **AI Registry → Prompts**.

## API (http://localhost:8080/docs)

| Method | Path | Does |
|---|---|---|
| GET | `/health` | postgres, mlflow, ollama status |
| POST | `/extract` | ticket text → validated `Ticket` |
| POST | `/ask` | FAQ answer with citations, or `not in FAQ` |
| POST | `/tickets` | full agent (always the strong version); refunds return `pending_approval` + `thread_id` |
| POST | `/approvals/{thread_id}` | staff decision `{approved, reviewer, role, code}`; `code` is the one-time code in the server log (`docker compose logs api`); idempotent, never pays twice |

## Guardrails (`src/agent/guardrails.py`, strong version only)

| Layer | Guardrail | How |
|---|---|---|
| input | message validation | Pydantic: not empty, max 2000 chars; malformed order ids (`ORD-12345`) are refused |
| input | prompt injection | LLM check with the **OpenAI SDK** (pinned `steps.guard` model via Groq's OpenAI-compatible API, prompt `src/prompts/injection_check/`). Flagged → answered from the FAQ only, no tools. Fail-closed |
| retrieval | indirect injection | FAQ passages containing instructions are dropped and logged; tools are chosen by code, never by passages |
| tools | arguments | strict Pydantic models (`ORD-######`, types, ranges, no extra fields) |
| tools | ownership | an order is only visible to its owner; the customer id comes from the backend (`X-Customer-Id` header standing in for auth), never from the message or the LLM |
| tools | refund policy | refundable status, amount = one payment, not already refunded, supervisor above 200 TND; checked before the gate and again before paying |
| output | data leakage | emails, phone numbers, card numbers and other customers' order ids are redacted from the reply |

## Ground rules

- No API key in the repo. Keys come from `.env` (gitignored).
- Every model call reads its pinned ID from `config/models.yaml` through `src/llm.py`. No floating aliases: Groq IDs are exact, Ollama tags also carry their digest.
- Every run writes `reports/runs/<run_id>.json` with model ID, prompt version, dataset version and date.
