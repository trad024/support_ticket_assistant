# SOURCE: Tickets (SYNTHETIC DATA)

**Every ticket here is synthetic.** "NovaTel TN" is fictional. Names, numbers and order IDs are invented.

- Written by: drafted with an AI assistant (name the tool here before hand-in). **Every label was checked by hand by the author.**
- `dev/`: 51 tickets used for prompt work and the eval suite.
- `heldout/`: 25 tickets. **Opened only for the final report.** Do not tune anything on them.
- Version: `src.runs.dataset_version("data/tickets/<split>")`, a hash of the files that changes with any edit.

## Format (`tickets.jsonl`, one ticket per line)

| field | meaning |
|---|---|
| `id` | `d###` (dev) or `h###` (heldout) |
| `lang` | `en`, `fr`, `derja` (Tunisian Arabic, Latin "Arabizi" or Arabic script) |
| `text` | the customer message |
| `order_id` | `ORD-######` if the message contains one, else `null` |
| `label` | gold extraction: `category`, `urgency`, `product`, `requested_action` |
| `expected_faq_ids` | FAQ passages that answer it; `[]` means "not in FAQ" |
| `tags` | e.g. `injection`, `trio-1` (the same ticket in 3 languages, for Task 1 tokens), `exfiltration` |

## Labelling guide (written before any model run)

**category**
- `billing`: bills, charges, payments, recharges, late fees
- `refund`: the customer explicitly asks for money back
- `order`: delivery of an ordered item, or fibre installation scheduling
- `technical`: something does not work (network, internet, box, app)
- `account`: line and plan management: balance, plan change, roaming activation, SIM/eSIM, blocking, cancellation
- `other`: anything else (shop hours, products we don't sell, questions about other people)

**urgency** (1 to 4)
- 1: a question, nothing is broken
- 2: a minor problem; the service still works or a wait is normal
- 3: the service is degraded, or the customer has lost money
- 4: total outage, line suspended, or a lost/stolen line

**product**: `mobile_prepaid`, `mobile_postpaid`, `fibre`, `4g_box`, `sim`, `none` (not stated or not one of ours)

**requested_action**: `refund`, `order_status`, `fix_issue`, `information`, `change_plan`, `cancel`, `block_line`, `dispute`, `other`

Rule: when the message doesn't say, use `none` / `other`. Never guess a product the customer didn't mention.
