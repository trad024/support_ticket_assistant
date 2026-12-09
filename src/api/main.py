from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.api.core.client import make_http_client
from src.api.routes import health
from src.config import get_settings
from src.tracing import init_tracing


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_tracing()
    async with make_http_client(get_settings().http_timeout_s) as client:
        app.state.http_client = client
        yield  # client is closed on shutdown


app = FastAPI(title="Support Ticket Assistant (synthetic data)", version="0.1.0", lifespan=lifespan)
app.include_router(health.router)
