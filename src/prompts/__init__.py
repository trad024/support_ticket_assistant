"""Versioned prompt files: src/prompts/<name>/<version>.txt = '# header' lines, '---', then the template.

Git files are the source of truth; scripts/register_prompts.py pushes them to the MLflow registry (Task 2).
"""
from pathlib import Path

PROMPTS = Path(__file__).parent


def load_prompt(name: str, version: str) -> tuple[str, str]:
    """Return (header, template). The template uses {ticket}-style placeholders."""
    header, template = (PROMPTS / name / f"{version}.txt").read_text(encoding="utf-8").split("---\n", 1)
    return header.strip(), template.strip()


def render(template: str, **values: str) -> str:
    """Fill {name} placeholders. Not str.format: prompts contain literal JSON braces."""
    for key, value in values.items():
        template = template.replace("{" + key + "}", value)
    return template


def versions(name: str) -> list[str]:
    return sorted(p.stem for p in (PROMPTS / name).glob("v*.txt"))
