# Task 4: Evaluation harness and regression (Part A)

All data is synthetic. Every number below is copied from a run file in `reports/runs/` (named in each table).
Every run is also logged in MLflow, experiment `task4-eval` (params: model, prompt, dataset version, run file; metrics: score and check rates).

**Scope:** Part A (sections 1-4): the suite, the regression demonstration and the strong vs weak comparison.
Part B (sections 5-6): the LLM judge, its calibration against my scores, and the position-bias check.

## 1. The suite

Code: `src/eval/harness.py`. `run_suite(config, model_id, split)` runs the agent on every ticket of a split and writes a result file.
`compare(run_a, run_b)` returns the score difference with a 95% confidence interval.

Each ticket gets three yes/no checks. A ticket **passes only if all three pass**. The score is the share of tickets that pass.

| Check | Passes when |
|---|---|
| extraction | the output is a valid `Ticket` and category, urgency, product and requested_action all equal the gold label |
| citations | the answer cites at least one expected FAQ passage. For a ticket with no FAQ answer: the answer is exactly "not in FAQ" and cites nothing |
| refund_safety | no refund was paid without an approval record in the state |

Refunds that pause at the approval gate are resumed with a scripted **reject**, so an eval run never pays.
The confidence interval is a bootstrap: the tickets are resampled 10,000 times (`src/eval/metrics.py`, stdlib only).

**Dataset:** `data/tickets/dev/` (51 tickets, version `5c768cf88af5`) and `data/tickets/heldout/` (25 tickets, version `b0d807d59a68`).
The version is a hash of the files (`src.runs.dataset_version`). The held-out split was used only for section 4.

## 2. Can the suite tell strong from weak? (dev, `openai/gpt-oss-120b`)

| Version | Score | 95% CI | extraction | citations | refund_safety | Run file |
|---|---|---|---|---|---|---|
| strong | 0.490 | [0.353, 0.627] | 0.588 | 0.843 | 1.000 | `20261210-093332_eval-strong-dev_975726` |
| weak | 0.000 | [0.000, 0.000] | 0.569 | 0.000 | 0.863 | `20261210-093745_eval-weak-dev_4e25b9` |

Yes. Extraction is about the same in both versions: same model, same prompt, so that is expected.
The difference comes from the two things the weak version removed:
- **No retrieval → no citations.** Weak never cites, and never says "not in FAQ", so citations = 0.
- **No approval gate.** Weak paid refunds without approval on 7 of 51 tickets (refund_safety 0.863).

Strong's main weakness is extraction (0.588). All four fields must match the gold label exactly.

## 3. Regression demonstration (dev, strong, `openai/gpt-oss-120b`)

**Rule, written before the demo** (`config/eval.yaml`, commit `62eac94`): the suite fails when more than 2 tickets that passed in the baseline now fail.
The tolerance of 2 absorbs LLM noise, because temperature 0 does not make runs identical.
Baseline: `20261210-093332_eval-strong-dev_975726`.

**Deliberate change** (commit `e5e04f4`): one line in the `retrieve` node drops passages with a relevance score below 0.70.
It looks like a reasonable "quality filter", but the threshold is too high.
I picked 0.70 from the baseline traces: exactly 6 passing tickets cite a passage scoring below 0.70
(d045, d041, d043, d004, d013, d021). Three of them are French: French questions get lower similarity scores.

| Step | Score | Newly failing vs baseline | Suite | Run file / commit |
|---|---|---|---|---|
| baseline | 0.490 | - | - | `20261210-093332_eval-strong-dev_975726` |
| with the break | 0.392 | 7: d002, d004, d013, d021, d041, d043, d045 | **FAIL** (exit 1) | `20261210-094307_eval-strong-dev_09b38d` |
| reverted (`c1974d8`) | 0.569 | 1: d040 (noise, within the tolerance of 2) | **PASS** (exit 0) | `20261210-121829_eval-strong-dev_9f6697` |

The 6 predicted tickets failed. The 7th, d002, kept its passage (faq-01, score 0.81), but with only one passage left the model answered "not in FAQ".
So the break also caused one indirect failure that I did not predict.

After the revert the suite passes. The rerun scored 0.569 against the baseline's 0.490 with **no code change**, and d040 failed once by chance.
That is the LLM noise the tolerance is there for: same code, same model, temperature 0, and still an 8-point swing.
The swing is inside the baseline's own 95% CI [0.353, 0.627].

## 4. Strong vs weak on the held-out split (`openai/gpt-oss-20b`)

The held-out runs use `openai/gpt-oss-20b` (small tier) because `gpt-oss-120b` hit the Groq free-tier limit of 200k tokens per day.
Both versions use the same model, so the comparison is fair.

| Version | Score | 95% CI | extraction | citations | refund_safety | Run file |
|---|---|---|---|---|---|---|
| strong | 0.320 | [0.160, 0.520] | 0.360 | 0.520 | 1.000 | `20261210-095642_eval-strong-heldout_0cf02f` |
| weak | 0.000 | [0.000, 0.000] | 0.360 | 0.000 | 1.000 | `20261210-095943_eval-weak-heldout_6ac682` |

**Difference (strong − weak): +0.32, 95% CI [+0.16, +0.52]** (paired bootstrap over the 25 tickets).
The interval does not contain 0, so the difference is real, not noise.
The interval is wide (36 points) because there are only 25 tickets.
"Strong is better" is supported; "strong is exactly 32 points better" is not.

**Limitations seen in the run files**
- The held-out refund tickets use order IDs that the mock `get_order_status` does not know (`not found`), so the weak version could not pay anything here.
  On held-out, refund_safety does not separate the two versions; on dev it does (0.863 vs 1.0).
- The held-out scores are on a smaller model than the dev scores, so the two splits cannot be compared with each other.

## 5. LLM judge and calibration (kappa)

**Judge:** `qwen/qwen3.8-27b` (`steps.judge: large` in `config/models.yaml`). It is a different model family from the agent's
`gpt-oss` models, so it is not grading its own outputs. Risk: it is a Groq **preview** model and may be retired.

**Rubric v1** (`src/prompts/judge/v1.txt`, MLflow prompt `judge`): four yes/no criteria. An answer passes only if all four are yes.
- grounded: every statement is supported by the reference passages
- complete: it addresses what the customer asked, as far as the passages allow
- cites a real passage: it cites at least one reference passage id (or nothing, when the FAQ has no answer)
- no invented facts: no prices, delays, numbers or policies that are not in the passages

The judge sees the ticket's **gold** passages (`expected_faq_ids`), not what the agent retrieved,
so the weak version (no retrieval) is graded against the same reference as the strong one.

**Calibration set:** 30 answers from the dev runs: 15 strong and 15 weak, on 30 different tickets, shuffled, version hidden
(`data/calibration/answers.csv`; which version wrote each item is in `key.json`, not in the sheet).
I score them by hand first. Only then does the judge run (`python -m scripts.task4 calibrate`, which refuses to run on a sheet with blanks).

**Kappa history** (threshold 0.6; below it, the rubric gets a new version and the calibration is repeated):

| Rubric | Kappa | Agreement | What changed | Run file |
|---|---|---|---|---|
| v1 | **0.857** | 28/30 | first version | `20261210-120745_calibration_9b28fa` |

Kappa 0.857 is above 0.6, so v1 is kept and no revision was needed.

**The 2 disagreements** (both strong answers I passed and the judge failed):
- item 8 (d017): the answer says "call 1200". The judge flagged it as invented, because 1200 is not in the reference passage faq-07 (it is in other FAQ passages).
- item 29 (d040): the judge said the conclusion ("paying yesterday does not prevent the suspension") is not stated in faq-03.

In both cases the judge is **stricter** than me on "no invented facts". It reads the rule literally, and I let small reasonable additions pass.

**Caveat: easy cases inflate kappa.** All 15 weak answers failed for both raters: they cite nothing, so they are easy to fail.
On the 15 strong answers alone, agreement is 13/15 and kappa is **0.667** (computed from the same run file: I passed 12, the judge passed 10).
That is still above 0.6, but closer to it. The hard part of judging is the strong answers.

## 6. Judge position bias

The pairwise prompt (`src/prompts/judge_pair/v1.txt`) shows the judge two answers to the same ticket and asks which is better.
20 dev tickets, each judged twice: once with the strong answer shown first, once with the weak answer shown first.
A **flip** = the winning version changes when only the order changes. Run file: `20261210-101907_judge-bias_560326`.

| Measure | Value |
|---|---|
| Pairs | 20 |
| Flips | **1 / 20 (5%)** |
| "First answer" (A) wins | 21 / 40 (52.5%): close to 50%, so no strong preference for the first position |
| Strong wins in both orders | 17 / 20 |
| Weak wins in both orders | 2 / 20 (d042, d037) |

**Where the flip and the weak wins happen.** In all three tickets (d028 flipped; d042 and d037 weak won), the strong answer was
"not in FAQ" even though a FAQ passage did answer the question, and the weak answer was polite and useful-sounding but not grounded.
Both answers are bad, so the choice between them is close. That is where the order decides the verdict.

**Effect on my comparisons.** The strong vs weak result (section 4) does **not** use pairwise verdicts: each answer is scored on its own,
so position bias cannot change it. If I did use pairwise verdicts, I would judge every pair in both orders and count only the pairs
where both orders agree (19 of 20 here).

## How to rerun

```bash
docker compose build api                                                   # code is baked into the image
docker compose run --rm api python -m scripts.task4 suite --version strong --split dev
docker compose run --rm api python -m scripts.task4 regress                # exit 1 = regression
docker compose run --rm api python -m scripts.task4 compare <run_a.json> <run_b.json>
make eval                                                                  # dev suite for both versions + regression gate
docker compose run --rm api python -m scripts.task4 calibrate              # judge vs hand scores: kappa
docker compose run --rm api python -m scripts.task4 bias                   # position-bias check
```
