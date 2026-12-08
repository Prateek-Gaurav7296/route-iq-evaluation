# Route-iQ evaluation

Offline bake-off engine that scores candidate models **once per task** and writes a **static routing table** for the Route-iQ routing engine.

Task classification is a different component. This package does not choose a model at request time. The router reads `results/routing_table.json`.

## What it produces

For each of five tasks, exactly three slots (when enough models pass the quality bar):

| Slot | Meaning |
|---|---|
| `high` | Highest quality among eligible models |
| `good` | Remaining eligible model (neither `high` nor `cheapest`) |
| `cheapest` | Lowest mean cost among eligible models, distinct from `high` when possible |

Models below the quality threshold, missing capabilities, or with an incomplete run are **excluded**. They never occupy a slot.

Tasks:

- `creative_writing`
- `summarisation`
- `coding`
- `extraction`
- `doc_qa`

Default bake-off: **3 OpenRouter models × 20 cases × 5 tasks**, **budget $10**.

Datasets are v1.1 bake-off sets (distractors, unanswerable QA, hidden coding tests, messy extraction). They are good enough to **rank three cheap candidates** and freeze a routing table. They are **not** a substitute for production logs, human review of creative writing, or a large held-out set. Re-bake when real traffic exists.

## Setup

Python 3.12+. Copy `.env.example` to `.env` and set `OPENROUTER_API_KEY`.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Dry-run estimate (no network):

```bash
python -m route_iq_eval.cli estimate
```

Live bake-off (spends OpenRouter credit, capped at $10):

```bash
python -m route_iq_eval.cli bake-off
```

Outputs:

- `results/routing_table.json` — contract the routing engine should import
- `results/routing_table.csv`
- `results/routing_table.md`
- `experiments/bakeoff.db` — per-case audit trail
- `.cache/responses/` — identical requests are not billed again

## Configure models

`configs/models.yaml` is the catalog (IDs, capabilities, **pricing snapshot**, max tokens).

`configs/eval.yaml` assigns **exactly three** `candidate_model_ids` per task and sets `budget_usd: 10.0`.

Change model IDs there. The runner never hardcodes a vendor family.

## Quality

Deterministic scorers only. No paid judge model.

| Task | Score |
|---|---|
| Creative writing | Constraint coverage, forbidden terms, length, diversity |
| Summarisation | Key-point coverage, length, fidelity |
| Coding | Parse + sandboxed hidden tests (no network, 3s timeout) |
| Extraction | JSON schema presence + field-level P/R/F1 |
| Doc QA | Exact match, token F1, citation grounding, refusal on unanswerable |

## Budget

Before each HTTP call the ledger **reserves** a pessimistic amount. If the remaining budget cannot cover it, no further calls are scheduled. Provider-reported cost is preferred; otherwise token × snapshot rates; if both are missing, the reserve is consumed and flagged.

Cache hits settle at **$0** incurred cost.

## Tests

```bash
pytest
```

CI uses a scripted provider. Live OpenRouter calls are not required.
