"""Settings (from env / .env) and the pinned model config. Shared by the API and the scripts."""
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    groq_api_key: str = ""
    pg_url: str = "postgresql://tickets:change-me@localhost:5432/tickets"  # host run; docker uses tickets-db
    mlflow_tracking_uri: str = "http://localhost:5000"
    ollama_url: str = "http://localhost:11434"

    lmnr_project_api_key: str = ""
    lmnr_base_url: str = "http://localhost"
    lmnr_http_port: int = 8000
    lmnr_grpc_port: int = 8001

    http_timeout_s: float = 30.0


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def load_models(path: Path = ROOT / "config" / "models.yaml") -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))
