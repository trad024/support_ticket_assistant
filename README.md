# Support Ticket Assistant

Support ticket assistant for a **fictional** Tunisian telecom operator. All data in this repo is **synthetic**.

It answers FAQ questions (RAG over pgvector), extracts ticket fields into a strict schema, and acts through two tools (`get_order_status`, `issue_refund`, where refunds need human approval).

## Stack

FastAPI · LangGraph · Groq + Ollama · PostgreSQL/pgvector · MLflow (prompt registry + runs) · Laminar (traces) · Docker Compose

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
| POST | `/tickets` | full agent (`version: strong\|weak`); refunds return `pending_approval` + `thread_id` |
| POST | `/approvals/{thread_id}` | human decision `{approved, reviewer, role}`; idempotent, never pays twice |

## Ground rules

- No API key in the repo. Keys come from `.env` (gitignored).
- Every model call reads its pinned ID from `config/models.yaml` through `src/llm.py`. No floating aliases: Groq IDs are exact, Ollama tags also carry their digest.
- Every run writes `reports/runs/<run_id>.json` with model ID, prompt version, dataset version and date.
