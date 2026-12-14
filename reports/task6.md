# Task 6: Model tier recommendation and currency watcher

All data is synthetic. Every number comes from a run file in `reports/runs/`.

**Recommendation: keep `openai/gpt-oss-120b` for extraction.** The cheaper `openai/gpt-oss-20b` scored 24 points lower on the
held-out tickets (the rule allows 5), and it costs **more** per correct ticket.

## 1. Tiers

Pinned in `config/models.yaml`. Groq prices are in USD per 1M tokens, from https://console.groq.com/docs/models (checked 2026-12-11).

| Tier | Groq | Price in / out | Ollama (local, $0) |
|---|---|---|---|
| small | `openai/gpt-oss-20b` | 0.17 / 0.36 | `llama3.2:1b` |
| medium | `openai/gpt-oss-120b` | 0.33 / 0.71 | `llama3.2:3b` |
| large | `qwen/qwen3.8-27b` (preview) | 0.80 / 4.00 | `qwen2.5:7b` |

**Recommended tier per step**

| Step | Tier | Why |
|---|---|---|
| extraction | **medium** (no change) | The small model fails the quality rule (section 3). |
| answer | **medium** (no change) | Not tested on two models, so there is no evidence for a change. |
| plan_action | small (no change) | This step is plain code and calls no model today. The tier only matters if that changes. |

## 2. Currency watcher

`src/watch/watch.py` compares two saved snapshots and reports every changed field, with the date and source URL.
A model that disappears from the list is reported as REMOVED. It reads saved files only: somebody has to save a new snapshot.

| Run | Result | Run file |
|---|---|---|
| 2026-12-09 vs 2026-12-11 (real prices) | 0 changes | `20261211-161519_watch_e0d7c3` |
| 2026-12-11 vs a test copy with one edited price | **1 change found:** `gpt-oss-120b` output 0.71 -> 0.99 | `20261211-161522_watch_4372f6` |

## 3. Replay: extraction on two models

25 held-out tickets (version `b0d807d59a68`), prompt `extract` v5, one retry if the output is invalid, like the agent.
A **success** is a valid output with all four fields equal to the gold label (the same check as Task 4).

| | `gpt-oss-120b` (current) | `gpt-oss-20b` (cheaper) |
|---|---|---|
| Quality: correct tickets | **17 / 25 (0.68)** | 11 / 25 (0.44) |
| 95% CI | [0.48, 0.84] | [0.24, 0.64] |
| Valid outputs | 25 / 25 | 16 / 25 |
| Cost per 1,000 tickets | $0.272 | **$0.224** |
| **Cost per 1,000 correct tickets** | **$0.399** | $0.509 |
| p95 latency | 1.62 s | **1.21 s** |
| Run file | `20261211-161840_replay-medium-heldout_c6ff3e` | `20261211-162146_replay-small-heldout_d48e67` |

**Cheaper per call, more expensive per result.** The small model is 18% cheaper per ticket. But it gets fewer tickets right, and its failed
tries and retries still cost money. Each *correct* ticket costs 27% more.

### The decision
Rule, committed before the replay (`config/eval.yaml`): accept the cheaper model only if its score is at most 5 points lower.

Difference (20b minus 120b): **-0.24, 95% CI [-0.48, 0.00]** (`20261211-162146_replay-decision_9b4928`). It breaks the rule, so **we keep the current tier**.

**How sure are we?** The interval touches 0, so this does **not** prove that the small model is worse.
But the rule asks the cheaper model to show it is good enough, and it did not.

### Why the small model failed
All 20 of its invalid tries were broken JSON. Every one had the same typo: an extra quote at the end (`"confidence":0.9"}`).
When its output was valid, it was right 11 times out of 16 (0.69), about the same as the big model (0.68).
So the problem looks like JSON formatting, not understanding. (These 16 may also be the easier tickets.)

## 4. Risks

- **Small test.** With 25 tickets, the intervals are wide. p95 is nearly the slowest ticket, and each model ran once.
- **Quality is not high.** Even the big model gets 8 of 25 tickets wrong, most often on urgency (5 of 8).
- **The held-out tickets were already used in Task 4.** The prompt was not changed since, but they are no longer brand new.
- **The large tier is a preview model.** It runs the judge and the injection check, and Groq may remove it. If it goes, the injection check
  fails closed: every message is treated as an attack and no tool runs. The watcher would report it as REMOVED.

## 5. Rollback plan

Nothing changes now, so there is nothing to roll back. If a later test supports the small model:
1. Change one line in `config/models.yaml`: `extraction: small`.
2. Send it 10% of the traffic with the canary rule from Task 5.
3. If the rule triggers, set the line back to `medium` and rebuild the API.

## 6. Next step

Turn on Groq's JSON mode for extraction, which should stop the broken JSON, and test it **on the dev tickets first**. If it works, replay both models.
I did not do it here, because fixing the model after seeing its held-out score would not be a fair test.

## How to rerun

```bash
docker compose build api
docker compose run --rm api python -m src.watch.watch src/watch/snapshots/groq-2026-12-09.json src/watch/snapshots/groq-2026-12-11.json
docker compose run --rm api python -m src.eval.replay
```
