"""
Layer 3 — GenAI-assisted exception summarisation.

SCOPE AND LIMITS (state these in an interview before anything else):
  - The LLM receives ONLY aggregated exception data, never raw bank records.
  - The LLM does NOT decide, approve, post, or clear anything.
  - Every figure in the output is computed in SQL and passed in. The model
    writes narrative around numbers it is given; it never calculates them.
  - Output is a draft for a human reviewer, labelled as such.

This is the difference between an assistive control and an uncontrolled one.
An auditor will ask exactly this question.
"""

import json
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "output" / "2026-03" / "reconciliation.db"
OUT = ROOT / "output"


SYSTEM_PROMPT = """You are assisting a finance team with a month-end bank-to-ledger reconciliation review.

You will receive aggregated exception statistics as JSON. Write a concise summary for a Finance Manager.

STRICT RULES:
1. Use ONLY the numbers in the JSON. Never estimate, extrapolate, or invent a figure.
2. Do not recommend posting, clearing, writing off, or approving any item. Recommend investigation steps only.
3. If the data is insufficient to explain a cause, say the cause is undetermined. Do not speculate.
4. Refer to items by exception category and count, never by inventing transaction details.
5. End with the line: "Draft prepared with AI assistance. Requires review and sign-off by a qualified preparer."

FORMAT:
- Opening: 2 sentences on overall reconciliation health.
- Priority Items: bullets for High-priority categories, each with count, value at risk, and a plausible investigation step.
- Data Quality: bullets for Low-priority items.
- Recommended Actions: 3-4 numbered steps, ordered by value at risk.

Keep it under 350 words. Plain business English."""


def build_payload(conn) -> dict:
    """Assemble the ONLY data the model is allowed to see."""
    headline = pd.read_sql("SELECT * FROM v_recon_headline", conn).iloc[0]
    summary = pd.read_sql("SELECT * FROM v_exception_summary", conn)

    top_items = pd.read_sql("""
        SELECT exception_type, priority,
               ROUND(ABS(amount_diff), 2) AS amount_usd
        FROM recon_classified
        WHERE exception_type <> 'Matched'
        ORDER BY ABS(amount_diff) DESC
        LIMIT 5
    """, conn)

    return {
        "period": "March 2026",
        "currency": "USD",
        "total_items_reconciled": int(headline["total_items"]),
        "matched_items": int(headline["matched_items"]),
        "exception_items": int(headline["exception_items"]),
        "exception_rate_pct": float(headline["exception_rate_pct"]),
        "breakdown": summary[summary["exception_type"] != "Matched"]
                     .to_dict(orient="records"),
        "largest_exceptions_by_value": top_items.to_dict(orient="records"),
    }


def call_llm(payload: dict) -> str:
    """Placeholder for the API call.

    Deliberately not wired to a live key in this repository. Swap in your
    provider's SDK here. The payload is already sanitised.
    """
    raise NotImplementedError(
        "Insert your LLM client here. Pass SYSTEM_PROMPT as the system message "
        "and json.dumps(payload) as the user message."
    )


if __name__ == "__main__":
    conn = sqlite3.connect(DB)
    payload = build_payload(conn)
    conn.close()

    (OUT / "genai_payload.json").write_text(json.dumps(payload, indent=2))
    (OUT / "genai_prompt.txt").write_text(
        SYSTEM_PROMPT + "\n\n--- INPUT ---\n" + json.dumps(payload, indent=2)
    )

    print("Sanitised payload written to output/genai_payload.json")
    print("Full prompt written to output/genai_prompt.txt")
    print("\nNote: no raw transaction rows are included in the payload.")
