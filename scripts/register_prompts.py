"""Push src/prompts/extract/v*.txt to the MLflow prompt registry. Safe to re-run.

    python -m scripts.register_prompts                 # register any new version
    python -m scripts.register_prompts --promote v4    # point the 'production' alias at v4

Git files are the source of truth and are immutable once registered: change a prompt = add a new vN file.
"""
import argparse

import mlflow
from mlflow.exceptions import MlflowException

from src.config import get_settings, load_models
from src.prompts import load_prompt, versions

NAME = "extract"


def _mlflow_template(template: str) -> str:
    return template.replace("{ticket}", "{{ticket}}")  # MLflow uses {{double}} braces


def _registered() -> dict[str, tuple[int, str]]:
    """git version -> (registry version, registered template)."""
    out, i = {}, 1
    while True:
        try:
            p = mlflow.genai.load_prompt(f"prompts:/{NAME}/{i}")
        except MlflowException:
            return out
        out[p.tags.get("git_version")] = (i, p.template)
        i += 1


def register_all() -> dict[str, int]:
    """Register every git version not yet in MLflow. Returns git version -> registry version."""
    mlflow.set_tracking_uri(get_settings().mlflow_tracking_uri)
    have = _registered()
    for v in versions(NAME):
        header, template = load_prompt(NAME, v)
        if v in have:
            if have[v][1] != _mlflow_template(template):
                raise SystemExit(f"{NAME}/{v}.txt changed after it was registered: add a new version instead")
            continue
        change = next(l for l in header.splitlines() if l.startswith("# change:"))[len("# change:"):].strip()
        p = mlflow.genai.register_prompt(name=NAME, template=_mlflow_template(template),
                                         commit_message=change, tags={"git_version": v})
        have[v] = (p.version, p.template)
        print(f"registered {NAME}/{v} as registry version {p.version}")
    return {v: reg for v, (reg, _) in have.items()}


def promote(version: str) -> None:
    alias = load_models()["prompts"][NAME]
    mlflow.genai.set_prompt_alias(NAME, alias=alias, version=register_all()[version])
    print(f"prompts:/{NAME}@{alias} -> {version}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--promote")
    args = p.parse_args()
    promote(args.promote) if args.promote else print(register_all())
