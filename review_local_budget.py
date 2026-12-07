"""Review a running local app over HTTP using public/example inputs only.

Run after python fetch_budget_data.py --refresh and python budget_main.py:
    python review_local_budget.py
Writes a new live-refresh evidence receipt without overwriting earlier reviews.
This checks served layout and callbacks, not a browser screenshot or deployment.
"""
from datetime import datetime, timezone
import json
import math
from pathlib import Path

import requests

from budget_estimator.constants import CATEGORIES, DATA_DIR
from budget_estimator.data import load_cpi_bundle
from budget_estimator.pipeline import validate_complete_bundle


def components(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from components(child)
    elif isinstance(value, list):
        for child in value:
            yield from components(child)


def main():
    validate_complete_bundle()
    _, _, manifest = load_cpi_bundle(DATA_DIR)
    root = "http://127.0.0.1:8051"
    # Loopback requests must not be routed through an external proxy.
    session = requests.Session()
    session.trust_env = False
    home = session.get(root, timeout=20)
    home.raise_for_status()
    layout = session.get(root + "/_dash-layout", timeout=20)
    layout.raise_for_status()
    body = layout.json()
    fields = {v["props"]["id"]: v["props"] for v in components(body)
              if isinstance(v.get("props"), dict) and "id" in v["props"]}
    dependencies = session.get(root + "/_dash-dependencies", timeout=20)
    dependencies.raise_for_status()
    output = next(d["output"] for d in dependencies.json() if "budget-summary.children" in d["output"])
    outputs = [dict(id=item.rsplit(".", 1)[0], property=item.rsplit(".", 1)[1])
               for item in output.strip(".").split("...")]
    rows = [dict(key=c["key"], amount=c["example_amount"]) for c in CATEGORIES]
    inputs = [dict(id="budget-input", property="data", value=rows),
              dict(id="monthly-income", property="value", value=4500),
              dict(id="monthly-savings", property="value", value=0),
              dict(id="historical-reference", property="value", value=fields["historical-reference"]["value"]),
              dict(id="historical-comparison", property="value", value=fields["historical-comparison"]["value"])]
    response = session.post(root + "/_dash-update-component", timeout=30,
                            json=dict(output=output, outputs=outputs, inputs=inputs,
                                      state=[], changedPropIds=["budget-input.data"]))
    response.raise_for_status()
    result = response.json()["response"]
    cards = result["budget-summary"]["children"]
    assert len(cards) == 9, result["budget-message"]
    prediction_component = result["category-predictions"]["children"]
    table = prediction_component["props"]["children"][-1]["props"]["data"]
    assert len(table) == 6
    for row in table:
        for column in ("current", "next_amount", "final_amount"):
            amount = float(row[column].replace("$", "").replace(",", ""))
            assert math.isfinite(amount) and amount >= 0
    report = json.loads((DATA_DIR / "bls_budget_forecast_report.json").read_text(encoding="utf-8"))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    receipt = dict(checked_at_utc=stamp, url=root, source_sha256=manifest["sha256"],
                   retrieved_at_utc=manifest["retrieved_at_utc"], latest_common_month=manifest["latest_common_month"],
                   http_status={"/": home.status_code, "/_dash-layout": layout.status_code,
                                "/_dash-update-component": response.status_code},
                   summary_cards=cards, category_predictions=table,
                   forecast_status=result["forecast-status"]["children"],
                   selected_models=report["selected_models_by_category"],
                   operational_models=report["operational_models_by_category"],
                   fallbacks=report["operational_fallbacks"],
                   test_scores=report["test_mae_percentage_points_by_horizon"],
                   review_limit="Browser automation host unavailable; served layout and real HTTP callback reviewed programmatically.",
                   inputs="Built-in example amounts; not personal household data")
    directory = Path(__file__).resolve().parent / "evidence" / "live_refresh"
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / f"review_{stamp}.json"
    destination.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in receipt.items() if k not in ("forecast_status", "summary_cards")}, indent=2))
    print(f"Saved review receipt: {destination}")


if __name__ == "__main__":
    main()
