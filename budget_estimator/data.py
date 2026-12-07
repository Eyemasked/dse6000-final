import hashlib
import json
from pathlib import Path

import pandas as pd
import numpy as np

from budget_estimator.constants import CATEGORY_METRICS, CPI_SERIES


EXPECTED_COLUMNS = {"series_id", "metric", "date", "value"}
BASELINE_MONTH = pd.Timestamp("2015-12-01")
QUALITY_RULE_VERSION = 1
MAX_LAG_MONTHS = 2


def validate_cpi_frame(frame, require_recent=False, today=None):
    """Deterministic cleanup used by every refresh, training run, and app load.

    Trim identifiers/numeric text; parse commas; retain BLS suppression markers
    as missing. Reject duplicates, invalid dates, nonfinite/nonpositive values,
    and wrong series. Reindex absent months in the wide result only: never
    interpolate, forward-fill, clip shocks, or replace missing prices with zero.
    """
    if frame.columns.duplicated().any():
        raise ValueError("CPI data contains duplicate column names.")
    missing_columns = EXPECTED_COLUMNS - set(frame.columns)
    if missing_columns:
        raise ValueError(f"CPI data is missing columns: {sorted(missing_columns)}")
    if frame.empty:
        raise ValueError("CPI data contains no observations.")

    clean = frame.copy()
    clean["series_id"] = clean["series_id"].astype(str).str.strip()
    clean["metric"] = clean["metric"].astype(str).str.strip()
    clean["date"] = pd.to_datetime(clean["date"], errors="raise")
    if clean["date"].isna().any():
        raise ValueError("CPI dates must not be missing.")
    if clean["date"].dt.tz is not None:
        raise ValueError("CPI dates must be timezone-naive monthly dates.")
    current_month = (pd.Timestamp.today() if today is None else pd.Timestamp(today)).to_period("M").to_timestamp()
    if clean["date"].gt(current_month).any():
        raise ValueError("CPI dates must not be future months.")
    if clean["value"].map(lambda value: isinstance(value, (bool, np.bool_))).any():
        raise ValueError("CPI index observations must not be boolean values.")
    original_values = clean["value"].map(
        lambda v: v.strip().replace(",", "") if isinstance(v, str) else v
    ).replace({"": np.nan, "-": np.nan, "–": np.nan, "—": np.nan})
    clean["value"] = pd.to_numeric(original_values, errors="coerce")
    invalid_values = original_values.notna() & clean["value"].isna()
    if invalid_values.any():
        raise ValueError(f"CPI data contains {int(invalid_values.sum())} nonnumeric values.")
    if not (clean["date"].dt.day.eq(1) & clean["date"].eq(clean["date"].dt.normalize())).all():
        raise ValueError("CPI dates must be monthly start dates.")
    if clean.duplicated(["series_id", "date"]).any():
        raise ValueError("CPI data contains duplicate series/month records.")

    actual_series = set(zip(clean["series_id"], clean["metric"]))
    expected_series = set(CPI_SERIES.items())
    if actual_series != expected_series:
        missing = sorted(expected_series - actual_series)
        unexpected = sorted(actual_series - expected_series)
        raise ValueError(
            f"CPI series mismatch; missing={missing}, unexpected={unexpected}."
        )

    present_values = clean["value"].dropna()
    if not np.isfinite(present_values).all():
        raise ValueError("CPI index observations must be finite when present.")
    if present_values.le(0).any():
        raise ValueError("CPI index observations must be positive when present.")

    for metric in CPI_SERIES.values():
        observations = clean.loc[clean["metric"].eq(metric)].set_index("date")["value"]
        if BASELINE_MONTH not in observations.index or pd.isna(observations.loc[BASELINE_MONTH]):
            raise ValueError(f"{metric} has no valid CPI value for {BASELINE_MONTH:%Y-%m}.")
        if require_recent:
            freshness_limit = (
                current_month - pd.DateOffset(months=MAX_LAG_MONTHS)
            )
            latest = observations.dropna().index.max()
            if latest < freshness_limit:
                raise ValueError(
                    f"{metric} is stale: latest value is {latest:%Y-%m}; "
                    f"expected at least {freshness_limit:%Y-%m}."
                )

    wide = (
        clean.pivot(index="date", columns="metric", values="value")
        .sort_index()
        .asfreq("MS")
    )
    if not wide[CATEGORY_METRICS].notna().all(axis=1).any():
        raise ValueError("No CPI month has complete data for all selected budget categories.")
    if require_recent:
        latest_common = wide[CATEGORY_METRICS].dropna().index.max()
        if latest_common < freshness_limit:
            raise ValueError(f"Latest common CPI month is stale: {latest_common:%Y-%m}.")
    return clean.sort_values(["metric", "date"]).reset_index(drop=True), wide


def cpi_quality_report(wide):
    """Describe validated data, including reference series and allowed gaps.

    Call only after validate_cpi_frame succeeds. Missingness is a warning,
    not a claim that every selected model has sufficient recent history.
    """
    coverage = {}
    for metric in CPI_SERIES.values():
        values = wide[metric]
        coverage[metric] = dict(
            role="prediction_target" if metric in CATEGORY_METRICS else "reference_only",
            expected_months=len(values), observed_months=int(values.notna().sum()),
            missing_months=int(values.isna().sum()),
            first_observed_month=str(values.first_valid_index().date()),
            latest_observed_month=str(values.last_valid_index().date()),
        )
    return {
        "rule_version": QUALITY_RULE_VERSION,
        "rules_document": "BUDGET_DATA_QUALITY.md",
        "validation_status": "passed",
        "baseline_month": str(BASELINE_MONTH.date()),
        "maximum_publication_lag_months": MAX_LAG_MONTHS,
        "series_coverage": coverage,
        "warnings": [f"{metric}: {details['missing_months']} missing monthly observations; no imputation"
                     for metric, details in coverage.items() if details["missing_months"]],
        "cleanup_policy": "trim identifiers; normalize numeric text and suppression markers; reject invalid values; no imputation",
        "missing_months": {metric: [str(date.date()) for date in wide.index[wide[metric].isna()]]
                           for metric in CPI_SERIES.values()},
        "latest_common_month": str(wide[CATEGORY_METRICS].dropna().index.max().date()),
    }


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_cpi_bundle(data_dir, require_recent=True):
    data_dir = Path(data_dir)
    csv_path = data_dir / "bls_budget_cpi.csv"
    manifest_path = data_dir / "bls_budget_cpi_manifest.json"
    if not csv_path.is_file() or not manifest_path.is_file():
        raise FileNotFoundError(
            f"Validated budget CPI bundle missing under {data_dir}. "
            "Run `python fetch_budget_data.py` before starting the app."
        )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("sha256") != sha256_file(csv_path):
        raise ValueError("Budget CPI bundle hash does not match its manifest; refresh the data.")
    if manifest.get("series") != CPI_SERIES:
        raise ValueError("Budget CPI manifest uses unexpected series; refresh the data.")

    frame, wide = validate_cpi_frame(
        pd.read_csv(csv_path),
        require_recent=require_recent,
    )
    return frame, wide, manifest
