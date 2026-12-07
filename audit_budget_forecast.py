"""Capture reproducible, non-personal evidence before changing forecast artifacts."""
import json
from pathlib import Path

import pandas as pd

from budget_estimator.constants import CATEGORY_METRICS, DATA_DIR
from budget_estimator.data import load_cpi_bundle, sha256_file


def main():
    destination = Path(__file__).resolve().parent / "evidence" / "forecast_review_2026-12-06"
    destination.mkdir(parents=True, exist_ok=True)
    if (destination / "before_report.json").exists() and (destination / "data_audit.json").exists():
        print(f"Preserved existing before-change evidence under {destination}; no files overwritten.")
        return
    _, wide, manifest = load_cpi_bundle(DATA_DIR, require_recent=False)
    report_path = DATA_DIR / "bls_budget_forecast_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    snapshot = destination / "before_report.json"
    if not snapshot.exists():
        snapshot.write_text(json.dumps(report, indent=2), encoding="utf-8")
    rows = []
    for metric in CATEGORY_METRICS:
        series = wide[metric]
        changes = series.pct_change(fill_method=None) * 100
        largest = changes.abs().nlargest(5).index
        rows.append({
            "metric": metric,
            "missing_months": [str(d.date()) for d in series.index[series.isna()]],
            "largest_monthly_changes": [dict(month=str(d.date()), value=float(series.loc[d]),
                                             previous=float(series.shift(1).loc[d]),
                                             change_pct=float(changes.loc[d])) for d in largest],
            "test_endpoint_errors": {name: values.get(metric)
                                     for name, values in report["test_mae_by_category"].items()},
        })
    audit = {"source_sha256": sha256_file(DATA_DIR / "bls_budget_cpi.csv"),
             "manifest": manifest, "categories": rows,
             "prior_test_origin": report["test_origin"]}
    (destination / "data_audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
