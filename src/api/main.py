import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.api.core.client import make_http_client
from src.api.core.errors import add_exception_handlers
from src.api.core.logging import add_request_logging, setup_logging
from src.api.routes import agent, health
from src.api.services.agent_service import AgentService
from src.config import get_settings, load_models
from src.prompts import registry
from src.tracing import init_tracing


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    init_tracing()
    # new src/prompts/<name>/vN.txt files -> MLflow registry. Fails fast if MLflow is down or a
    # registered prompt file was edited (compose starts the api only once mlflow is healthy).
    await asyncio.to_thread(registry.sync_all)
    async with make_http_client(get_settings().http_timeout_s) as client:  # one shared client per process
        app.state.http_client = client
        app.state.agent = AgentService(client, provider=load_models()["default_provider"])
        yield  # client is closed on shutdown


app = FastAPI(
    title="Support Ticket Assistant (synthetic data)",
    version="0.2.0",
    description="Fictional NovaTel TN support agent. Refunds pause for human approval: "
                "POST /tickets returns status=pending_approval and a thread_id, then POST /approvals/{thread_id}.",
    lifespan=lifespan,
)
add_exception_handlers(app)
add_request_logging(app)
app.include_router(health.router)
app.include_router(agent.router)
