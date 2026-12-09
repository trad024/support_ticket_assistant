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
docker compose run --rm api python -m pytest
```

## Ground rules

- No API key in the repo. Keys come from `.env` (gitignored).
- Every model call reads its pinned ID from `config/models.yaml` through `src/llm.py`. No floating aliases (`tests/test_config.py` enforces this).
- Every run writes `reports/runs/<run_id>.json` with model ID, prompt version, dataset version and date.
