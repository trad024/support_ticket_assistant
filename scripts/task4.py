"""Task 4: evaluation suite.

    python -m scripts.task4 suite --version strong --split dev
    python -m scripts.task4 compare <run_a.json> <run_b.json>
    python -m scripts.task4 regress                 # strong on dev vs the baseline in config/eval.yaml; exit 1 on failure
"""
import argparse
import asyncio
import json
import sys

import yaml

from lmnr import Laminar

from src.config import ROOT, load_models
from src.eval.harness import compare, regression, run_suite
from src.llm import model_for
from src.tracing import init_tracing


def suite(version: str, split: str, provider: str, tier: str | None = None):
    config = {"version": version, "provider": provider, "tier": tier}
    path = asyncio.run(run_suite(config, model_for("extraction", provider, tier)["model_id"], split))
    print(f"-> {path.name}\n{json.dumps(json.loads(path.read_text(encoding='utf-8'))['results']['summary'], indent=2)}")
    return path


def cmd_suite(args) -> None:
    suite(args.version, args.split, args.provider, args.tier)


def cmd_regress(args) -> None:
    rule = yaml.safe_load((ROOT / "config" / "eval.yaml").read_text(encoding="utf-8"))["regression"]
    new = suite("strong", "dev", args.provider)
    result = regression(ROOT / rule["baseline"], new, rule["max_new_failures"])
    print(json.dumps(result, indent=2))
    print("REGRESSION SUITE: " + ("PASS" if result["passed"] else "FAIL"))
    sys.exit(0 if result["passed"] else 1)


def cmd_compare(args) -> None:
    print(json.dumps(compare(args.run_a, args.run_b), indent=2))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("suite")
    s.add_argument("--version", choices=["strong", "weak"], default="strong")
    s.add_argument("--split", choices=["dev", "heldout"], default="dev")
    s.add_argument("--provider", default=load_models()["default_provider"])
    s.add_argument("--tier", choices=["small", "medium", "large"], help="override the tier of the agent's LLM steps")
    s.set_defaults(fn=cmd_suite)
    c = sub.add_parser("compare")
    c.add_argument("run_a")
    c.add_argument("run_b")
    c.set_defaults(fn=cmd_compare)
    r = sub.add_parser("regress")
    r.add_argument("--provider", default=load_models()["default_provider"])
    r.set_defaults(fn=cmd_regress)
    args = p.parse_args()
    init_tracing()
    try:
        args.fn(args)
    finally:
        Laminar.flush()


if __name__ == "__main__":
    main()
