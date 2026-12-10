"""Task 4 Part B: judge calibration (kappa vs a human) and the position-bias check.

Answers come from the existing strong and weak dev runs (config/eval.yaml), so no agent calls are needed.
    export_sheet()  -> data/calibration/answers.csv: 30 answers (15 strong, 15 weak, shuffled, version hidden)
                       for the human to score BEFORE the judge runs
    calibrate()     -> judge the same 30, Cohen's kappa between human and judge verdicts
    bias_check()    -> 20 strong/weak pairs judged in both orders; how often the winner flips
"""
import csv
import json
import random

import yaml

from src.config import ROOT
from src.data import DATA, load_tickets
from src.eval.harness import load_run
from src.eval.judge import judge_answer, judge_pair, reference_passages
from src.eval.metrics import cohen_kappa
from src.llm import model_for
from src.prompts import registry
from src.runs import dataset_version, save_run

CFG = yaml.safe_load((ROOT / "config" / "eval.yaml").read_text(encoding="utf-8"))["calibration"]
SHEET = ROOT / CFG["sheet"]
KEY = SHEET.with_name("key.json")        # which version wrote each item: not shown in the sheet
N_PER_VERSION, N_PAIRS, SEED = 15, 20, 7
HUMAN_YES, HUMAN_NO = {"1", "pass", "yes", "y"}, {"0", "fail", "no", "n"}


def _answers(run_key: str) -> dict[str, dict]:
    """ticket id -> {answer, citations} from a dev run, skipping tickets that ended without an answer."""
    cases = load_run(ROOT / CFG[run_key])["results"]["cases"]
    return {c["id"]: {"answer": c["answer"], "citations": c["citations"]} for c in cases if c["answer"]}


def export_sheet() -> str:
    if SHEET.exists():
        raise FileExistsError(f"{SHEET.name} exists: never overwrite human scores")
    rng = random.Random(SEED)
    tickets = {t["id"]: t for t in load_tickets("dev")}
    strong, weak = _answers("strong_run"), _answers("weak_run")
    ids = sorted(set(strong) & set(weak))
    rng.shuffle(ids)
    picked = [(i, "strong", strong[i]) for i in ids[:N_PER_VERSION]] + \
             [(i, "weak", weak[i]) for i in ids[N_PER_VERSION:2 * N_PER_VERSION]]   # 30 different tickets
    rng.shuffle(picked)

    SHEET.parent.mkdir(parents=True, exist_ok=True)
    with SHEET.open("w", newline="", encoding="utf-8-sig") as f:   # utf-8-sig: Excel shows Arabic correctly
        w = csv.writer(f)
        w.writerow(["item", "ticket_id", "question", "reference_passages", "answer", "cited_ids", "human_pass", "human_note"])
        for n, (tid, _, a) in enumerate(picked, 1):
            t = tickets[tid]
            w.writerow([n, tid, t["text"], reference_passages(t), a["answer"], ", ".join(a["citations"]), "", ""])
    KEY.write_text(json.dumps({n: v for n, (_, v, _) in enumerate(picked, 1)}, indent=1), encoding="utf-8")
    return str(SHEET.relative_to(ROOT))


def _read_sheet() -> list[dict]:
    rows = list(csv.DictReader(SHEET.open(encoding="utf-8-sig")))
    blank = [r["item"] for r in rows if r["human_pass"].strip().lower() not in HUMAN_YES | HUMAN_NO]
    if blank:
        raise ValueError(f"score every item first (human_pass = 1 or 0). Missing: items {', '.join(blank)}")
    return rows


def calibrate() -> dict:
    rows = _read_sheet()
    tickets = {t["id"]: t for t in load_tickets("dev")}
    version = json.loads(KEY.read_text(encoding="utf-8"))
    items = []
    for r in rows:
        cited = [c.strip() for c in r["cited_ids"].split(",") if c.strip()]
        j = judge_answer(tickets[r["ticket_id"]], r["answer"], cited)
        human = r["human_pass"].strip().lower() in HUMAN_YES
        items.append({"item": int(r["item"]), "ticket_id": r["ticket_id"], "version": version[r["item"]],
                      "human": human, "judge": j["verdict"], "judge_criteria": {k: j[k] for k in j if k not in ("reason", "rubric")},
                      "judge_reason": j["reason"], "human_note": r["human_note"]})
        print(f"  item {r['item']:>2} human={'pass' if human else 'fail'} judge={'pass' if j['verdict'] else 'fail'}"
              f"{'' if human == j['verdict'] else '   <- DISAGREE'}", flush=True)

    kappa = round(cohen_kappa([i["human"] for i in items], [i["judge"] for i in items]), 3)
    agree = sum(i["human"] == i["judge"] for i in items)
    rubric = registry.load("judge")[1]
    result = {"kappa": kappa, "agreement": f"{agree}/{len(items)}", "threshold": 0.6, "ok": kappa >= 0.6,
              "rubric": rubric, "disagreements": [i["item"] for i in items if i["human"] != i["judge"]], "items": items}
    path = save_run("calibration", model_for("judge")["model_id"], rubric, dataset_version(SHEET.parent), result)
    return {**{k: result[k] for k in ("kappa", "agreement", "ok", "rubric", "disagreements")}, "run_file": path.name}


def bias_check() -> dict:
    """Each pair is judged twice: (A=strong, B=weak) and (A=weak, B=strong). A flip = the winning VERSION changes."""
    rng = random.Random(SEED)
    tickets = {t["id"]: t for t in load_tickets("dev")}
    strong, weak = _answers("strong_run"), _answers("weak_run")
    ids = sorted(i for i in set(strong) & set(weak) if strong[i]["answer"] != weak[i]["answer"])
    pairs = []
    for tid in rng.sample(ids, N_PAIRS):
        first = judge_pair(tickets[tid], strong[tid], weak[tid])    # strong shown first
        second = judge_pair(tickets[tid], weak[tid], strong[tid])   # weak shown first
        win1 = {"A": "strong", "B": "weak"}.get(first)
        win2 = {"A": "weak", "B": "strong"}.get(second)
        pairs.append({"ticket_id": tid, "strong_first": first, "weak_first": second,
                      "winner_strong_first": win1, "winner_weak_first": win2, "flipped": win1 != win2})
        print(f"  {tid} strong-first -> {win1}, weak-first -> {win2}{'   <- FLIP' if win1 != win2 else ''}", flush=True)

    verdicts = [p[k] for p in pairs for k in ("strong_first", "weak_first")]
    result = {"pairs": len(pairs), "flips": sum(p["flipped"] for p in pairs),
              "flip_rate": round(sum(p["flipped"] for p in pairs) / len(pairs), 3),
              "position_A_wins": f"{verdicts.count('A')}/{len(verdicts)}",
              "strong_wins_both_orders": sum(p["winner_strong_first"] == p["winner_weak_first"] == "strong" for p in pairs),
              "unusable_verdicts": verdicts.count(None), "prompt": registry.load("judge_pair")[1], "details": pairs}
    path = save_run("judge-bias", model_for("judge")["model_id"], result["prompt"], dataset_version(DATA / "tickets" / "dev"), result)
    return {**{k: v for k, v in result.items() if k != "details"}, "run_file": path.name}
