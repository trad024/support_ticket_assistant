"""Task 6 currency watcher: what changed between two saved snapshots of a provider's models and prices?

    python -m src.watch.watch <old snapshot> <new snapshot>

It only reads saved files; it never goes online. The change report is a run file in reports/runs/.
"""
import hashlib
import json
import sys
from pathlib import Path

from src.runs import save_run


def find_changes(old: dict, new: dict) -> list[dict]:
    """old, new: {model_id: {field: value}}. One entry per changed field; added and removed models count too."""
    changes = []
    for model in sorted(set(old) | set(new)):
        if model not in new:
            changes.append({"model": model, "field": "model", "old": "listed", "new": "REMOVED"})
        elif model not in old:
            changes.append({"model": model, "field": "model", "old": "not listed", "new": "ADDED"})
        else:
            for field in sorted(set(old[model]) | set(new[model])):
                before, after = old[model].get(field), new[model].get(field)
                if before != after:
                    changes.append({"model": model, "field": field, "old": before, "new": after})
    return changes


def self_check() -> None:
    old = {"a": {"price": 1}, "b": {"price": 2}}
    assert find_changes(old, old) == []
    assert find_changes(old, {"a": {"price": 9}, "b": {"price": 2}}) == [{"model": "a", "field": "price", "old": 1, "new": 9}]
    assert find_changes(old, {"a": {"price": 1}})[0]["new"] == "REMOVED"
    assert find_changes({}, {"a": {"price": 1}})[0]["new"] == "ADDED"


if __name__ == "__main__":
    self_check()
    old_path, new_path = Path(sys.argv[1]), Path(sys.argv[2])
    old, new = json.loads(old_path.read_text(encoding="utf-8")), json.loads(new_path.read_text(encoding="utf-8"))
    changes = find_changes(old["models"], new["models"])
    report = {"old_snapshot": old_path.name, "old_date": old["date"], "new_snapshot": new_path.name,
              "new_date": new["date"], "source": new["source"], "changes": changes}
    path = save_run("watch", "none", "none", hashlib.sha256(new_path.read_bytes()).hexdigest()[:12], report)
    print(f"{old['date']} -> {new['date']}, source {new['source']}")
    for c in changes:
        print(f"  CHANGED {c['model']} {c['field']}: {c['old']} -> {c['new']}")
    print(f"{len(changes)} change(s). Report: {path.name}")
