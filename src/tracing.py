"""Laminar tracing. Call init_tracing() once at startup (API lifespan or top of a script)."""
from lmnr import Laminar

from src.config import get_settings


def init_tracing() -> bool:
    s = get_settings()
    if not s.lmnr_project_api_key:
        return False  # tracing off (e.g. unit tests); runs still write their result file
    Laminar.initialize(
        project_api_key=s.lmnr_project_api_key,
        base_url=s.lmnr_base_url,
        http_port=s.lmnr_http_port,
        grpc_port=s.lmnr_grpc_port,
    )
    return True
