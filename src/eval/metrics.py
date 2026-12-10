"""Evaluation statistics, stdlib only: Cohen's kappa and bootstrap confidence intervals."""
import random
from collections import Counter

BOOTSTRAP_RESAMPLES = 10_000


def cohen_kappa(a: list, b: list) -> float:
    """Agreement between two raters beyond chance. 1 = perfect, 0 = chance level."""
    assert len(a) == len(b) and a, "need two equal, non-empty lists"
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb[k] for k in ca) / n ** 2
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def _percentile_ci(samples: list[float], level: float) -> tuple[float, float]:
    samples = sorted(samples)
    lo = samples[int((1 - level) / 2 * len(samples))]
    hi = samples[int((1 + level) / 2 * len(samples)) - 1]
    return round(lo, 4), round(hi, 4)


def bootstrap_ci(scores: list[float], level: float = 0.95, seed: int = 0) -> dict:
    """Mean of per-case scores with a percentile bootstrap CI (cases resampled with replacement)."""
    rng = random.Random(seed)
    n = len(scores)
    means = [sum(rng.choices(scores, k=n)) / n for _ in range(BOOTSTRAP_RESAMPLES)]
    return {"mean": round(sum(scores) / n, 4), "ci": _percentile_ci(means, level), "n": n}


def paired_bootstrap(a: dict[str, float], b: dict[str, float], level: float = 0.95, seed: int = 0) -> dict:
    """Difference b - a on the cases both runs share, resampling cases (pairs) together.

    The difference is 'real' only when the interval does not contain 0.
    """
    ids = sorted(set(a) & set(b))
    assert ids, "the two runs share no cases"
    diffs = [b[i] - a[i] for i in ids]
    rng = random.Random(seed)
    n = len(diffs)
    means = [sum(rng.choices(diffs, k=n)) / n for _ in range(BOOTSTRAP_RESAMPLES)]
    lo, hi = _percentile_ci(means, level)
    return {"diff": round(sum(diffs) / n, 4), "ci": (lo, hi), "n": n, "level": level,
            "real": lo > 0 or hi < 0}


if __name__ == "__main__":  # self-check: python -m src.eval.metrics
    assert cohen_kappa([1, 0, 1, 0], [1, 0, 1, 0]) == 1.0
    assert cohen_kappa([1, 1, 0, 0], [1, 0, 1, 0]) == 0.0           # agreement exactly at chance
    assert round(cohen_kappa([1, 1, 1, 0], [1, 1, 0, 0]), 3) == 0.5
    same = paired_bootstrap({"x": 1, "y": 0}, {"x": 1, "y": 0})
    assert same["diff"] == 0 and not same["real"]
    big = paired_bootstrap({str(i): 0 for i in range(30)}, {str(i): 1 for i in range(30)})
    assert big["real"] and big["ci"] == (1.0, 1.0)
    ci = bootstrap_ci([1, 0] * 20)
    assert ci["mean"] == 0.5 and ci["ci"][0] < 0.5 < ci["ci"][1]
    print("metrics ok")
