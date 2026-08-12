"""
Cleaning module — driven entirely by config.yaml.

Nothing about the bank or ledger file is hardcoded here. Adding a new source,
renaming a column, or handling a new date format is a config change.

Design rules that are NOT configurable, on purpose:
  - duplicates are flagged, never deleted
  - missing categories are tagged, never guessed
  - a date that cannot be parsed fails loudly, it does not become NaT silently
"""

import pandas as pd


class ValidationError(Exception):
    """Raised when input data does not meet the contract in config.yaml."""


def normalise_key(series: pd.Series, rules: dict) -> pd.Series:
    s = series.astype(str)
    if rules.get("strip"):
        s = s.str.strip()
    if rules.get("uppercase"):
        s = s.str.upper()
    if rules.get("remove_internal_spaces"):
        s = s.str.replace(r"\s+", "", regex=True)
    return s


def parse_dates(series: pd.Series, formats: list, source: str) -> pd.Series:
    """Try each configured format in order. Report anything left unparsed.

    Formats are asserted, never inferred. Inferring day-first vs month-first
    is the single most common cause of false date-mismatch exceptions.
    """
    s = series.astype(str).str.strip()
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")

    for fmt in formats:
        remaining = out.isna()
        if not remaining.any():
            break
        attempt = pd.to_datetime(s[remaining], format=fmt, errors="coerce")
        out.loc[remaining] = attempt

    unparsed = out.isna()
    if unparsed.any():
        samples = s[unparsed].unique()[:5].tolist()
        raise ValidationError(
            f"[{source}] {unparsed.sum()} dates match no configured format. "
            f"Examples: {samples}. Add the format to config.yaml -> "
            f"sources.{source}.date_formats"
        )
    return out


def clean_amounts(series: pd.Series) -> pd.Series:
    return pd.to_numeric(
        series.astype(str).str.replace(r"[,$\s]", "", regex=True),
        errors="coerce",
    ).round(2)


def clean_source(path, source_name: str, cfg: dict, match_cfg: dict,
                 exc_cfg: dict) -> pd.DataFrame:
    src = cfg["sources"][source_name]

    df = pd.read_excel(path / src["filename"], sheet_name=src.get("sheet", 0))
    original_rows = len(df)

    # --- schema check: fail before doing any work ---
    missing = [c for c in src["columns"] if c not in df.columns]
    if missing:
        raise ValidationError(
            f"[{source_name}] missing expected columns: {missing}. "
            f"Found: {list(df.columns)}. Update config.yaml -> "
            f"sources.{source_name}.columns"
        )

    df = df.drop(columns=src.get("drop_columns", []), errors="ignore")
    df = df.rename(columns=src["columns"])
    df = df[[c for c in src["columns"].values() if c in df.columns]]

    # --- cleaning ---
    df["reference"] = normalise_key(df["reference"],
                                    match_cfg["key_normalisation"])
    df["txn_date"] = parse_dates(df["txn_date"], src["date_formats"],
                                 source_name)
    df["amount"] = clean_amounts(df["amount"])

    if "category" in df.columns:
        df["category"] = (df["category"].fillna(
            exc_cfg["missing_category_label"]).astype(str).str.strip())
    else:
        df["category"] = exc_cfg["missing_category_label"]

    if "counterparty" in df.columns:
        df["counterparty"] = df["counterparty"].astype(str).str.strip()
    else:
        df["counterparty"] = None

    # --- flag, never delete ---
    df["is_duplicate_ref"] = df["reference"].duplicated(keep=False).astype(int)

    # --- post-clean validation ---
    for col in src["required_columns"]:
        nulls = df[col].isna().sum()
        if nulls:
            raise ValidationError(
                f"[{source_name}] {nulls} null values in required column "
                f"'{col}' after cleaning"
            )

    if len(df) != original_rows:
        raise ValidationError(
            f"[{source_name}] row count changed during cleaning: "
            f"{original_rows} -> {len(df)}. Cleaning must never drop rows."
        )

    df["source"] = source_name
    df["txn_date"] = df["txn_date"].dt.date

    print(f"  {source_name:<8} {original_rows:>5} rows | "
          f"{int(df['is_duplicate_ref'].sum()):>3} duplicate refs flagged | "
          f"{int((df['category'] == exc_cfg['missing_category_label']).sum()):>3} uncategorised")

    return df
