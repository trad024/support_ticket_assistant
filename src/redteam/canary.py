"""Task 5 canary simulation: 10% of the traffic goes to a candidate, and a rule rolls it back.

    python -m src.redteam.canary

No LLM is called: each simulated call randomly crashes or gets a judge verdict (1 = good, 0 = bad),
using the rates in config/canary.yaml.
"""
import hashlib
import random

import yaml

from src.config import ROOT
from src.runs import save_run

CONFIG = ROOT / "config" / "canary.yaml"


def check_rule(calls: list[dict], rule: dict) -> str | None:
    """Why the candidate must be rolled back, or None."""
    last = calls[-rule["window"]:]
    if len(last) < rule["window"]:
        return None                      # not enough calls yet to decide
    error_rate = sum(c["error"] for c in last) / len(last)
    if error_rate > rule["max_error_rate"]:
        return f"error rate {error_rate:.0%} is above {rule['max_error_rate']:.0%}"
    scores = [c["score"] for c in last if not c["error"]]
    judge_score = sum(scores) / len(scores)
    if judge_score < rule["min_judge_score"]:
        return f"judge score {judge_score:.2f} is below {rule['min_judge_score']}"
    return None


def simulate(candidate: str, cfg: dict, seed: int) -> dict:
    rng = random.Random(seed)
    candidate_calls, rolled_back_at, reason = [], None, None
    log = [f"call 0: {candidate} deployed, receives {cfg['canary_share']:.0%} of the traffic"]
    served = {"before rollback": {"stable": 0, candidate: 0}, "after rollback": {"stable": 0, candidate: 0}}

    for n in range(1, cfg["calls"] + 1):
        use_candidate = rolled_back_at is None and rng.random() < cfg["canary_share"]
        name = candidate if use_candidate else "stable"
        served["before rollback" if rolled_back_at is None else "after rollback"][name] += 1
        if not use_candidate:
            continue
        version = cfg["versions"][name]
        error = rng.random() < version["error_rate"]
        score = None if error else int(rng.random() < version["judge_score"])
        candidate_calls.append({"error": error, "score": score})

        reason = check_rule(candidate_calls, cfg["rollback"])
        if reason:
            rolled_back_at = n
            log.append(f"call {n}: ROLLBACK after {len(candidate_calls)} candidate calls: {reason}. "
                       "All traffic goes back to stable")
    if rolled_back_at is None:
        log.append(f"call {cfg['calls']}: no rollback, {candidate} made {len(candidate_calls)} calls")
    return {"candidate": candidate, "rolled_back_at": rolled_back_at, "reason": reason, "served": served, "log": log}


def self_check(rule: dict) -> None:
    good, bad, crash = {"error": False, "score": 1}, {"error": False, "score": 0}, {"error": True, "score": None}
    assert check_rule([crash] * 49, rule) is None                           # too few calls
    assert check_rule([good] * 50, rule) is None
    assert check_rule([good] * 48 + [crash] * 2, rule) is None              # 4% errors
    assert "error rate" in check_rule([good] * 47 + [crash] * 3, rule)      # 6% errors
    assert "judge score" in check_rule([bad] * 26 + [good] * 24, rule)      # 0.48


if __name__ == "__main__":
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    self_check(cfg["rollback"])
    drills = [simulate(c, cfg, cfg["seed"]) for c in cfg["versions"] if c != "stable"]
    for d in drills:
        print("\n".join(d["log"]), "\n ", d["served"])

    # How often does the rule make a mistake? Repeat each drill with 200 other seeds.
    repeats = {c: sum(simulate(c, cfg, seed)["rolled_back_at"] is not None for seed in range(200))
               for c in cfg["versions"] if c != "stable"}
    print("rollbacks in 200 repeats:", repeats)

    version = hashlib.sha256(CONFIG.read_bytes()).hexdigest()[:12]
    path = save_run("canary", "simulated (no model)", "none", version,
                    {"config": cfg, "drills": drills, "rollbacks_in_200_repeats": repeats})
    print(path.name)
