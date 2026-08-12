"""
Monthly reconciliation runner.

    python run_month.py 2026-03

Drop next month's files into data/raw/<period>/ and run the same command.
No code changes. No copy-paste. That is the entire point.

Every run appends one line to output/history.csv, so exception rate is
trended month over month. A jump in the rate is itself a control signal —
it usually means something changed upstream, not that the recon is wrong.
"""

import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from clean import clean_source, ValidationError  # noqa: E402


def load_config() -> dict:
    return yaml.safe_load((ROOT / "config.yaml").read_text())


def run_sql(conn, cfg):
    sql = (ROOT / "src" / "reconcile.sql").read_text()
    sql = sql.format(
        amount_tolerance=cfg["matching"]["amount_tolerance"],
        date_tolerance=cfg["matching"]["date_tolerance_days"],
        materiality=cfg["exceptions"]["materiality_threshold"],
        missing_category=cfg["exceptions"]["missing_category_label"],
    )
    conn.executescript(sql)
    conn.commit()


def check_controls(headline: pd.Series, n_records: int, cfg: dict,
                   history: pd.DataFrame) -> list:
    """Automated control checks. These are what make it a monthly control
    rather than a one-off script."""
    c = cfg["controls"]
    alerts = []

    if n_records < c["min_expected_records"]:
        alerts.append(
            f"LOW VOLUME: {n_records} records, expected at least "
            f"{c['min_expected_records']}. Check the extract is complete.")

    rate = headline["exception_rate_pct"]
    if rate > c["max_expected_exception_rate_pct"]:
        alerts.append(
            f"HIGH EXCEPTION RATE: {rate}% exceeds threshold of "
            f"{c['max_expected_exception_rate_pct']}%.")

    if len(history) > 0:
        prior = history.iloc[-1]
        delta = rate - prior["exception_rate_pct"]
        if abs(delta) > c["max_variance_vs_prior_month_pct"]:
            alerts.append(
                f"RATE MOVEMENT: {delta:+.2f}pp vs {prior['period']} "
                f"({prior['exception_rate_pct']}% -> {rate}%). "
                f"Investigate what changed upstream.")

    return alerts


def main(period: str):
    cfg = load_config()
    raw = ROOT / "data" / "raw" / period
    out = ROOT / "output" / period
    out.mkdir(parents=True, exist_ok=True)

    if not raw.exists():
        sys.exit(f"No input folder: {raw}\n"
                 f"Create it and drop the source files in.")

    print("=" * 66)
    print(f"RECONCILIATION — period {period}")
    print("=" * 66)
    print("Cleaning")

    frames = {}
    for name in cfg["sources"]:
        frames[name] = clean_source(raw, name, cfg,
                                    cfg["matching"], cfg["exceptions"])

    db = out / "reconciliation.db"
    if db.exists():
        db.unlink()
    conn = sqlite3.connect(db)

    for name, df in frames.items():
        df.to_sql(f"{name}_clean", conn, index=False, if_exists="replace")
        df.to_csv(out / f"{name}_clean.csv", index=False)

    run_sql(conn, cfg)

    headline = pd.read_sql("SELECT * FROM v_recon_headline", conn).iloc[0]
    summary = pd.read_sql("SELECT * FROM v_exception_summary", conn)
    detail = pd.read_sql(
        "SELECT * FROM recon_classified ORDER BY "
        "CASE priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END, "
        "ABS(COALESCE(amount_diff,0)) DESC", conn)
    conn.close()

    exceptions = detail[detail["exception_type"] != "Matched"]

    # ---------- history & controls ----------
    hist_path = ROOT / "output" / "history.csv"
    history = pd.read_csv(hist_path) if hist_path.exists() else pd.DataFrame()
    history = history[history.get("period", pd.Series(dtype=str)) != period] \
        if len(history) else history

    alerts = check_controls(headline, len(frames["bank"]), cfg, history)

    new_row = pd.DataFrame([{
        "period": period,
        "run_timestamp": datetime.now().isoformat(timespec="seconds"),
        "total_items": int(headline["total_items"]),
        "matched_items": int(headline["matched_items"]),
        "exception_items": int(headline["exception_items"]),
        "recon_breaks": int(headline["recon_breaks"]),
        "data_quality_items": int(headline["data_quality_items"]),
        "exception_rate_pct": float(headline["exception_rate_pct"]),
        "break_rate_pct": float(headline["break_rate_pct"]),
        "total_value_at_risk": float(headline["total_value_at_risk"]),
        "control_alerts": len(alerts),
    }])
    history = pd.concat([history, new_row], ignore_index=True) \
        .sort_values("period")
    if cfg["output"]["append_to_history"]:
        history.to_csv(hist_path, index=False)

    # ---------- outputs ----------
    if cfg["output"]["write_excel"]:
        with pd.ExcelWriter(out / f"reconciliation_{period}.xlsx",
                            engine="openpyxl") as xl:
            new_row.T.to_excel(xl, sheet_name="Headline", header=False)
            summary.to_excel(xl, sheet_name="Exception Summary", index=False)
            exceptions.to_excel(xl, sheet_name="Exceptions", index=False)
            detail.to_excel(xl, sheet_name="Full Detail", index=False)
            history.to_excel(xl, sheet_name="Trend", index=False)
    if cfg["output"]["write_csv"]:
        exceptions.to_csv(out / "exceptions.csv", index=False)

    # ---------- console report ----------
    print("\nResults")
    print(f"  Items reconciled     {int(headline['total_items'])}")
    print(f"  Matched              {int(headline['matched_items'])}")
    print(f"  Reconciliation breaks{int(headline['recon_breaks']):>4}  "
          f"({headline['break_rate_pct']}%)")
    print(f"  Data-quality flags   {int(headline['data_quality_items'])}")
    print(f"  Total exception rate {headline['exception_rate_pct']}%")
    print(f"  Value at risk        {cfg['output']['currency']} "
          f"{headline['total_value_at_risk']:,.2f}")

    print("\nBreakdown")
    print(summary.to_string(index=False))

    if alerts:
        print("\nCONTROL ALERTS")
        for a in alerts:
            print(f"  ! {a}")
    else:
        print("\nControl checks: all passed")

    if len(history) > 1:
        print("\nTrend")
        print(history[["period", "total_items", "exception_rate_pct",
                       "break_rate_pct", "total_value_at_risk"]]
              .to_string(index=False))

    print("=" * 66)
    print(f"Written to {out}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raw_root = ROOT / "data" / "raw"
        periods = sorted(p.name for p in raw_root.iterdir() if p.is_dir()) \
            if raw_root.exists() else []
        msg = "Usage: python run_month.py <period>   e.g. 2026-03"
        if periods:
            msg += "\nAvailable periods in data/raw: " + ", ".join(periods)
        sys.exit(msg)
    try:
        main(sys.argv[1])
    except ValidationError as e:
        sys.exit(f"\nVALIDATION FAILED\n  {e}\n\n"
                 f"Nothing was written. Fix the input or config and re-run.")
