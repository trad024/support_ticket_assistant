"""Every run writes one result file: reports/runs/<run_id>.json with model, prompt and dataset versions."""
import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from src.config import ROOT

RUNS_DIR = ROOT / "reports" / "runs"


def dataset_version(folder: Path) -> str:
    """Short hash of all files in a dataset folder: changes whenever any ticket changes."""
    h = hashlib.sha256()
    for f in sorted(p for p in Path(folder).rglob("*") if p.is_file()):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:12]


def save_run(kind: str, model_id: str, prompt_version: str, dataset_version: str,
             results: dict | list, trace_id: str | None = None) -> Path:
    now = datetime.now(timezone.utc)
    run_id = f"{now:%Y%m%d-%H%M%S}_{kind}_{uuid.uuid4().hex[:6]}"
    record = {
        "run_id": run_id,
        "kind": kind,
        "date": now.isoformat(),
        "model_id": model_id,
        "prompt_version": prompt_version,
        "dataset_version": dataset_version,
        "trace_id": trace_id,
        "results": results,
    }
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    path = RUNS_DIR / f"{run_id}.json"
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return path
