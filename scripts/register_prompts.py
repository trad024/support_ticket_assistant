"""Sync all prompts (src/prompts/<name>/vN.txt) to the MLflow prompt registry. Safe to re-run.

    python -m scripts.register_prompts                          # register every new version of every prompt
    python -m scripts.register_prompts --promote extract v5     # point extract's alias at v5

The API runs the same sync at startup, so adding a vN file + restarting is enough to register it.
"""
import argparse
import logging

from src.prompts.registry import promote, sync_all

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--promote", nargs=2, metavar=("NAME", "VERSION"))
    args = ap.parse_args()
    if args.promote:
        promote(*args.promote)
        print(f"promoted {args.promote[0]} -> {args.promote[1]}")
    print(sync_all())
