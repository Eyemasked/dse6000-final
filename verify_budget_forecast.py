"""Save public-data forecast evidence and exercise the real Dash callback locally."""
import hashlib
import json
from pathlib import Path

from budget_estimator.app import (
    forecast_report, latest_month, months_to_current, server, update_budget,
)
from budget_estimator.constants import CATEGORIES, DATA_DIR


def main():
    root = Path(__file__).resolve().parent
    destination = root / "evidence" / "forecast_review_2026-12-06"
    destination.mkdir(parents=True, exist_ok=True)
    report_bytes = (DATA_DIR / "bls_budget_forecast_report.json").read_bytes()
    (destination / "after_report.json").write_bytes(report_bytes)
    client = server.test_client()
    http = {route: client.get(route).status_code for route in ("/", "/_dash-layout")}
    rows = [dict(key=c["key"], amount=c["example_amount"]) for c in CATEGORIES]
    result = update_budget(rows, 4500, 0, str(latest_month.date()), str(latest_month.date()))
    if not all(value == 200 for value in http.values()) or len(result[0]) != 9 or result[10] is None:
        raise AssertionError("Real-data HTTP or callback smoke test failed")
    artifacts = ["budget_estimator/forecasting.py", "budget_estimator/app.py",
                 "tests/test_budget_estimator.py", "train_budget_forecast.py"]
    evidence = dict(
        source_sha256=forecast_report["data_sha256"],
        report_sha256=hashlib.sha256(report_bytes).hexdigest(),
        code_sha256={name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in artifacts},
        http=http, callback_summary_cards=len(result[0]),
        publication_bridge_months=months_to_current,
        selected=forecast_report["selected_models_by_category"],
        operational=forecast_report["operational_models_by_category"],
        fallbacks=forecast_report["operational_fallbacks"],
        scores=forecast_report["test_mae_percentage_points_by_horizon"],
        coverage=forecast_report["test_observation_counts_by_horizon"],
        category_errors=forecast_report["test_mae_by_category_by_horizon"],
        uncertainty_text=str(result[10].children[-2]),
        note="Smoke uses built-in illustrative amounts, never personal budget inputs. "
             "Before and after headline errors use different coverage; compare new methods "
             "with baseline and previous Ridge on matched observations in scores.",
    )
    (destination / "verification.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
