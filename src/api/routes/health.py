import httpx
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from src.api.core.client import get_http_client
from src.api.services.health_service import check_all
from src.config import Settings, get_settings

router = APIRouter(tags=["health"])


class Health(BaseModel):
    status: str
    services: dict[str, bool]


@router.get("/health", response_model=Health)
async def health(response: Response,
                 client: httpx.AsyncClient = Depends(get_http_client),
                 settings: Settings = Depends(get_settings)):
    services = await check_all(client, settings)
    ok = all(services.values())
    if not ok:
        response.status_code = 503
    return Health(status="ok" if ok else "degraded", services=services)
