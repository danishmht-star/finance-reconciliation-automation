# Monthly Bank-to-Ledger Reconciliation — Automation Prototype

Config-driven reconciliation of bank transactions against general ledger
entries. Built to run **every month on new data without code changes**.

**Status:** portfolio prototype on representative data. Not deployed to any
business. No time saving claimed beyond what is measured and stated below.

---

## Running a month

```bash
python run_month.py 2026-03
```

That is the whole workflow. Drop the month's files into
`data/raw/<period>/` and run the same command. Nothing is copied, renamed,
or edited between months.

---

## What makes it reusable

Everything that varies between months lives in `config.yaml`. The code never
changes.

| Change next month | Fix |
|---|---|
| Column renamed in the bank export | one line in `config.yaml` |
| New date format appears | add to `date_formats` list |
| Materiality threshold revised | one number in config |
| Different tolerance agreed | one number in config |
| New source system added | new block under `sources:` |

### Demonstrated

Running April after March, the ledger export had switched to `DD/MM/YYYY`.
The pipeline **refused to run**:

```
VALIDATION FAILED
  [ledger] 10 dates match no configured format.
  Examples: ['23/04/2026', '25/04/2026', ...]
  Add the format to config.yaml -> sources.ledger.date_formats
Nothing was written.
```

It did not guess, did not silently produce `NaT`, and did not write a
partial report. One config line, re-run, done.

**A pipeline that fails loudly is a control. One that guesses is a liability.**

---

## Results

| Period | Items | Matched | Recon breaks | Break rate | Data-quality flags | Value at risk |
|---|---|---|---|---|---|---|
| 2026-03 | 218 | 182 | 27 | 12.39% | 9 | USD 103,908.34 |
| 2026-04 | 165 | 149 | 16 | 9.70% | 0 | USD 46,869.76 |

*Note: the 2026-04 period uses synthetic data generated to test the pipeline against a different data shape and date format. Only 2026-03 uses the supplied source files.*

Reconciliation breaks and data-quality flags are reported **separately**.
Combining them inflates the headline rate — March reads 16.51% combined but
the true break rate is 12.39%. Both figures are published rather than
choosing the flattering one.

---

## Automated control checks

Each run tests three thresholds from `config.yaml` and raises alerts:

- **Volume** — record count below expected minimum (incomplete extract)
- **Absolute rate** — exception rate above tolerance
- **Movement** — swing versus prior month beyond tolerance

April triggered: `RATE MOVEMENT: -6.81pp vs 2026-03`. A large *improvement*
is flagged as readily as a deterioration, because both usually mean something
changed upstream. Every run appends to `output/history.csv`, so the trend is
evidence, not memory.

---

## Architecture

```
config.yaml              all rules, tolerances, mappings, thresholds
run_month.py             single entry point, one period per run
src/clean.py             config-driven cleaning + schema validation
src/reconcile.sql        SQL template, tolerances injected at runtime
src/genai_summary.py     aggregates only -> LLM -> draft for human review

data/raw/<period>/       drop source files here
output/<period>/         report, exceptions, clean data, SQLite db
output/history.csv       month-over-month trend
```

---

## Non-negotiable design rules

Deliberately **not** configurable:

1. **Duplicates are flagged, never deleted.** Silent deletion is an audit failure.
2. **Missing categories are tagged, never guessed.** An inferred GL category is a misstatement risk.
3. **Cleaning cannot change the row count.** Asserted after every run.
4. **Unparseable dates halt the run.** No silent nulls.
5. **The LLM sees aggregates only and approves nothing.** No raw transaction rows leave the database.

---

## Data quality found in March

| Issue | Source | Rows | Treatment |
|---|---|---|---|
| Trailing whitespace in reference | Bank | 10 | Trimmed |
| Lowercase reference | Ledger | 9 | Uppercased |
| `MM/DD/YYYY` dates | Bank | 9 | Parsed month-first |
| `DD-Mon-YYYY` dates | Ledger | 8 | Parsed explicitly |
| Duplicate references | Both | 8 | Flagged, retained |
| Missing GL category | Bank | 9 | Tagged, classed as data quality |
| Empty `Notes` column | Ledger | 209 | Dropped, documented |

### Bug worth recording

The first March run reported two date mismatches of 118 days. Cause: the
bank's `03/22/2026` was being parsed day-first. Fixed by asserting format per
source in config rather than inferring. Silent date-parsing assumptions are
among the most common causes of false reconciliation breaks.

---

## Limitations

1. Single-key matching on `Reference`. Production would need fuzzy matching on amount + date + counterparty where no clean common reference exists.
2. No opening/closing balance roll-forward.
3. Single currency, no FX revaluation.
4. No many-to-one matching (part-payments, batched settlements).
5. GenAI layer is prompt-and-payload only; no live API key committed.
6. Data is representative, not from any employer or client.

---

## Setup

```bash
pip install -r requirements.txt
python run_month.py 2026-03
```
