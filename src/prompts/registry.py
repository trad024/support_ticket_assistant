"""Sync every prompt folder in src/prompts/ to the MLflow prompt registry, and load prompts back by alias.

Git files are the source of truth: src/prompts/<name>/vN.txt, immutable once registered.
- sync_all(): registers every new vN of every prompt. Safe to re-run; refuses a file edited after registration.
  A prompt that has no alias yet gets it on its newest version (bootstrap). After that, moving the alias is
  a deliberate act: promote(name, version).
- load(name): the template the alias points to, e.g. prompts:/answer@production.
"""
import logging
import re
from functools import lru_cache

import mlflow
from mlflow.exceptions import MlflowException

from src.config import get_settings, load_models
from src.prompts import PROMPTS, load_prompt, versions

log = logging.getLogger("prompts")


def prompt_names() -> list[str]:
    return sorted(p.name for p in PROMPTS.iterdir() if p.is_dir() and list(p.glob("v*.txt")))


def to_mlflow(template: str) -> str:
    """{name} -> {{name}} (MLflow's variable syntax). JSON braces like {"a": 1} are left alone."""
    return re.sub(r"(?<!\{)\{(\w+)\}(?!\})", r"{{\1}}", template)


def fill(template: str, **values: str) -> str:
    """Fill {{name}} variables of a registered template (str.format would choke on JSON braces)."""
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", value)
    return template


def alias_for(name: str) -> str:
    return load_models()["prompts"][name]


def _connect() -> None:
    mlflow.set_tracking_uri(get_settings().mlflow_tracking_uri)


def _registered(name: str) -> dict[str, tuple[int, str]]:
    """git version -> (registry version, registered template)."""
    out, i = {}, 1
    while True:
        try:
            p = mlflow.genai.load_prompt(f"prompts:/{name}/{i}")
        except MlflowException:
            return out
        out[p.tags.get("git_version")] = (i, p.template)
        i += 1


def _has_alias(name: str, alias: str) -> bool:
    try:
        mlflow.genai.load_prompt(f"prompts:/{name}@{alias}")
        return True
    except MlflowException:
        return False


def sync(name: str) -> dict[str, int]:
    """Register new git versions of one prompt. Returns git version -> registry version."""
    _connect()
    have = _registered(name)
    for v in versions(name):
        header, template = load_prompt(name, v)
        if v in have:
            if have[v][1] != to_mlflow(template):
                raise RuntimeError(f"{name}/{v}.txt changed after it was registered: add a new version instead")
            continue
        change = next(l for l in header.splitlines() if l.startswith("# change:"))[len("# change:"):].strip()
        p = mlflow.genai.register_prompt(name=name, template=to_mlflow(template),
                                         commit_message=change, tags={"git_version": v})
        have[v] = (p.version, p.template)
        log.info("registered prompt %s/%s as version %s", name, v, p.version)
    mapping = {v: reg for v, (reg, _) in have.items()}
    alias = alias_for(name)
    if not _has_alias(name, alias):                       # bootstrap only: never moves an existing alias
        newest = versions(name)[-1]
        mlflow.genai.set_prompt_alias(name, alias=alias, version=mapping[newest])
        log.info("prompt %s: alias @%s created on %s", name, alias, newest)
    return mapping


def sync_all() -> dict[str, dict[str, int]]:
    return {name: sync(name) for name in prompt_names()}


def promote(name: str, version: str) -> None:
    """Point the prompt's alias (from config/models.yaml) at a git version, e.g. promote('extract', 'v5')."""
    mlflow.genai.set_prompt_alias(name, alias=alias_for(name), version=sync(name)[version])
    load.cache_clear()


@lru_cache
def load(name: str) -> tuple[str, str]:
    """(template with {{vars}}, label like 'answer@production=v1') of the version the alias points to.
    Cached per process: after a promote, restart the API (or call load.cache_clear())."""
    _connect()
    alias = alias_for(name)
    p = mlflow.genai.load_prompt(f"prompts:/{name}@{alias}")
    return p.template, f"{name}@{alias}={p.tags.get('git_version', f'#{p.version}')}"
