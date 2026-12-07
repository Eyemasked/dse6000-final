import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from budget_estimator.calculations import (
    historical_estimates,
    projected_budget,
    scenario_cpi_path,
)
from budget_estimator.constants import (
    CATEGORIES,
    CATEGORY_METRICS,
    CPI_SERIES,
)
from budget_estimator.data import load_cpi_bundle, validate_cpi_frame
from budget_estimator.forecasting import (
    BASELINE,
    _score_models,
    evaluate_origins,
    budget_backtest_errors,
    _fit_model,
    forecast_budget_cpi,
    forecast_index,
    train_forecast_bundle,
)


def make_cpi_frame(months):
    rows = []
    for series_id, metric in CPI_SERIES.items():
        for month_number, date in enumerate(months):
            rows.append(
                {
                    "series_id": series_id,
                    "metric": metric,
                    "date": date,
                    "value": 100 + month_number,
                }
            )
    return pd.DataFrame(rows)


def make_wide_history(end_date="2025-12-01"):
    dates = pd.date_range("2015-12-01", end_date, freq="MS")
    values = {}
    steps = np.arange(len(dates), dtype=float)
    for number, metric in enumerate(CATEGORY_METRICS):
        values[metric] = (
            100
            * np.exp((0.001 + number * 0.0001) * steps)
            * (1 + 0.005 * np.sin(2 * np.pi * steps / 12))
        )
    return pd.DataFrame(values, index=dates)


class CpiDataTests(unittest.TestCase):
    def test_validation_preserves_missing_months_and_requires_all_series(self):
        months = pd.date_range("2015-12-01", periods=15, freq="MS")
        frame = make_cpi_frame(months)
        frame.loc[
            (frame["metric"] == CATEGORY_METRICS[0])
            & (frame["date"] == months[4]),
            "value",
        ] = np.nan

        clean, wide = validate_cpi_frame(
            frame,
            require_recent=True,
            today="2017-02-25 23:59:59",
        )

        self.assertTrue(pd.isna(wide.loc[months[4], CATEGORY_METRICS[0]]))
        self.assertEqual(len(clean), len(frame))
        with self.assertRaisesRegex(ValueError, "series mismatch"):
            validate_cpi_frame(frame.loc[frame["metric"] != CATEGORY_METRICS[0]])

    def test_bundle_load_checks_manifest_hash(self):
        months = pd.date_range("2015-12-01", periods=15, freq="MS")
        frame = make_cpi_frame(months)
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            csv_path = data_dir / "bls_budget_cpi.csv"
            frame.to_csv(csv_path, index=False, date_format="%Y-%m-%d")
            manifest = {
                "sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
                "series": CPI_SERIES,
            }
            (data_dir / "bls_budget_cpi_manifest.json").write_text(
                json.dumps(manifest), encoding="utf-8"
            )
            _, wide, _ = load_cpi_bundle(data_dir, require_recent=False)
            self.assertEqual(wide.index.max(), months[-1])

            manifest["sha256"] = "invalid"
            (data_dir / "bls_budget_cpi_manifest.json").write_text(
                json.dumps(manifest), encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "hash does not match"):
                load_cpi_bundle(data_dir, require_recent=False)


class BudgetCalculationTests(unittest.TestCase):
    def setUp(self):
        self.months = pd.date_range("2015-12-01", periods=15, freq="MS")
        self.wide = pd.DataFrame(
            {
                metric: np.arange(100, 115, dtype=float)
                for metric in CATEGORY_METRICS
            },
            index=self.months,
        )
        self.amounts = {category["key"]: 100 for category in CATEGORIES}

    def test_historical_fixed_basket_uses_category_cpi_ratio(self):
        result = historical_estimates(
            self.amounts,
            self.wide,
            self.months[0],
            self.months[10],
        )

        self.assertEqual(len(result), len(CATEGORIES))
        self.assertTrue(np.allclose(result["estimated"], 110))
        self.assertTrue(np.allclose(result["difference"], 10))

    def test_scenario_reaches_annual_assumption_after_twelve_months(self):
        annual_changes = {metric: 12 for metric in CATEGORY_METRICS}

        result = scenario_cpi_path(
            self.wide,
            self.months[-1],
            annual_changes,
            horizon=12,
        )

        baseline = self.wide.loc[self.months[-1], CATEGORY_METRICS]
        self.assertEqual(len(result), 12)
        self.assertTrue(np.allclose(result.iloc[-1], baseline * 1.12))
        with self.assertRaisesRegex(ValueError, "at least -100%"):
            scenario_cpi_path(
                self.wide,
                self.months[-1],
                {metric: -101 for metric in CATEGORY_METRICS},
            )

    def test_projection_reports_monthly_surplus_and_savings_gap(self):
        baseline = pd.Series(
            {metric: 100 for metric in CATEGORY_METRICS},
            dtype=float,
        )
        projected = pd.DataFrame(
            {metric: [100, 110] for metric in CATEGORY_METRICS},
            index=pd.date_range("2017-04-01", periods=2, freq="MS"),
        )

        details, monthly = projected_budget(
            self.amounts,
            baseline,
            projected,
            monthly_income=1000,
            monthly_savings=100,
        )

        self.assertEqual(len(details), 2 * len(CATEGORIES))
        self.assertEqual(monthly.loc[0, "expense"], 600)
        self.assertEqual(monthly.loc[0, "surplus"], 400)
        self.assertEqual(monthly.loc[0, "after_savings_target"], 300)
        self.assertEqual(monthly.loc[1, "expense"], 660)
        with self.assertRaisesRegex(ValueError, "nonnegative"):
            projected_budget(self.amounts, baseline, projected, monthly_income=-1)


class BudgetCoverageTests(unittest.TestCase):
    def test_prediction_only_view_and_category_changes(self):
        latest = pd.Timestamp.today().to_period("M").to_timestamp()
        months = pd.date_range("2015-12-01", latest, freq="MS")
        wide = pd.DataFrame(
            {metric: 100.0 for metric in CPI_SERIES.values()},
            index=months,
        )
        future_months = pd.date_range(latest + pd.offsets.MonthBegin(1), periods=12, freq="MS")
        forecast = pd.DataFrame(
            {metric: 100.0 for metric in CATEGORY_METRICS},
            index=future_months,
        )
        forecast[CATEGORY_METRICS[0]] = 110.0
        forecast[CATEGORY_METRICS[1]] = 90.0
        forecast.loc[future_months[-1], CATEGORY_METRICS[0]] = 120.0
        forecast.loc[future_months[-1], CATEGORY_METRICS[1]] = 80.0
        manifest = {"retrieved_at_utc": "test data"}
        report = {
            "selected_model": "Test forecast",
            "test_diagnostics": {
                "Test forecast": [
                    {"metric": CATEGORY_METRICS[0], "month": "2025-01-01",
                     "actual_change_pct": 1.0, "predicted_change_pct": 1.0}
                ]
            },
        }
        with patch(
            "budget_estimator.data.load_cpi_bundle",
            return_value=(None, wide, manifest),
        ), patch(
            "budget_estimator.data.sha256_file", return_value="test-hash"
        ), patch(
            "budget_estimator.forecasting.load_forecast_bundle",
            return_value=({"origin": str(latest.date())}, report),
        ), patch(
            "budget_estimator.forecasting.forecast_budget_cpi",
            return_value=forecast,
        ):
            from budget_estimator import app as budget_app

        layout = budget_app.server.test_client().get("/_dash-layout").get_data(as_text=True)
        self.assertIn("Other household costs are not included", layout)
        self.assertIn("not a complete household surplus or shortfall", layout)
        self.assertNotIn("Scenario change over 12 months", layout)
        self.assertNotIn("projection-method", layout)

        rows = [
            {
                "key": category["key"],
                "amount": 100,
            }
            for category in CATEGORIES
        ]
        result = budget_app.update_budget(
            rows, 1000, 100, str(latest.date()), str(latest.date())
        )
        cards = {card.children[0].children: card.children[1].children for card in result[0]}
        self.assertEqual(cards["Selected monthly expenses"], "$600.00")
        self.assertEqual(cards["Next-month change from current expenses"], "$0.00")
        self.assertEqual(cards["12-month change vs. current monthly expenses × 12"], "$0.00")
        self.assertEqual(cards["Next-month income minus selected expenses"], "$+400.00")
        self.assertEqual(cards["12-month income minus selected expenses"], "$+4,800.00")
        self.assertEqual(
            cards["12-month income minus selected expenses and savings target"],
            "$+3,600.00",
        )
        self.assertIn("selected expenses", result[6].layout.title.text)
        self.assertIn("Selected expense", result[8].layout.title.text)
        category_rows = result[10].children[-1].data
        self.assertEqual(category_rows[0]["next_change"], "+$10.00")
        self.assertEqual(category_rows[1]["next_change"], "-$10.00")
        self.assertEqual(category_rows[2]["next_change"], "$0.00")
        self.assertEqual(category_rows[0]["final_change"], "+$20.00")
        self.assertEqual(category_rows[1]["final_change"], "-$20.00")

        rows[0]["amount"] = 200
        increased = budget_app.update_budget(
            rows, None, 0, str(latest.date()), str(latest.date())
        )
        increased_cards = {
            card.children[0].children: card.children[1].children
            for card in increased[0]
        }
        self.assertEqual(increased_cards["Next-month change from current expenses"], "+$10.00")
        self.assertEqual(
            increased_cards["12-month change vs. current monthly expenses × 12"],
            "+$130.00",
        )
        self.assertIn("projected increase of $10.00", increased[10].children[1].children)
        self.assertNotIn("Next-month income minus selected expenses", increased_cards)

        rows[0]["amount"] = 0
        decreased = budget_app.update_budget(
            rows, None, 0, str(latest.date()), str(latest.date())
        )
        self.assertIn("decrease by $10.00", decreased[10].children[1].children)

        with patch.object(budget_app, "forecast_cpi", None), patch.object(
            budget_app, "forecast_unavailable", "Forecast data is missing."
        ):
            unavailable = budget_app.update_budget(
                rows, None, 0, str(latest.date()), str(latest.date())
            )
        self.assertEqual(unavailable[0], [])
        self.assertIn("Forecast data is missing.", unavailable[1].children)
        self.assertEqual(len(unavailable[4].data), 2)
        self.assertIsNone(unavailable[10])


class ForecastingTests(unittest.TestCase):
    def test_missing_middle_month_keeps_valid_endpoint_without_filling_gap(self):
        wide = make_wide_history()
        origin = wide.index[-13]
        missing = origin + pd.DateOffset(months=4)
        wide.loc[missing, CATEGORY_METRICS] = np.nan
        rows, exclusions = evaluate_origins(wide, [origin], ["No price change"])
        self.assertEqual(sum(r["horizon"] == 12 for r in rows), len(CATEGORY_METRICS))
        self.assertFalse(any(r["horizon"] == 4 for r in rows))
        self.assertEqual(len(exclusions), len(CATEGORY_METRICS))
        amounts = {c["key"]: 100 for c in CATEGORIES}
        errors = budget_backtest_errors(rows, amounts)
        self.assertIn("12", errors)
        self.assertNotIn("annual_total", errors)

    def test_simple_benchmarks_do_not_use_future_data_and_missing_history_is_explicit(self):
        series = make_wide_history()[CATEGORY_METRICS[0]]
        origin = series.index[-13]
        for name in ("No price change", "3-month trend", "6-month trend",
                     "Damped 6-month trend", "Simple average"):
            model = _fit_model(name, series, origin)
            expected = forecast_index(series, origin, 12, model)
            altered = series.copy()
            altered.loc[altered.index > origin] = 9999
            actual = forecast_index(altered, origin, 12, model)
            self.assertTrue(np.allclose(expected, actual), name)
        broken = series.copy()
        broken.loc[origin - pd.DateOffset(months=2)] = np.nan
        with self.assertRaisesRegex(ValueError, "complete recent"):
            _fit_model("3-month trend", broken, origin)

    def test_endpoint_score_is_not_the_average_path_error(self):
        wide = make_wide_history()
        origin = wide.index[-13]
        forecast = pd.Series(100.0, index=wide.index[-12:])
        wide.loc[origin:, CATEGORY_METRICS] = 100.0
        wide.loc[wide.index[-1], CATEGORY_METRICS] = 120.0
        with patch("budget_estimator.forecasting.forecast_index", return_value=forecast):
            scores, _, rows = _score_models(wide, origin, 12, names=[BASELINE])
        self.assertAlmostEqual(scores[BASELINE], 20.0)
        self.assertEqual(rows[BASELINE][-1]["horizon"], 12)

    def test_budget_errors_preserve_cancellation_and_annual_accumulation(self):
        amounts = {c["key"]: 100 for c in CATEGORIES}
        rows = [dict(origin="2020-01-01", horizon=h, metric=metric,
                     actual_change_pct=0.0, predicted_change_pct=float(h))
                for h in range(1, 13) for metric in CATEGORY_METRICS]
        result = budget_backtest_errors(rows, amounts)
        self.assertAlmostEqual(result["1"]["mae_dollars"], 6)
        self.assertAlmostEqual(result["12"]["mae_dollars"], 72)
        self.assertAlmostEqual(result["annual_total"]["mae_dollars"], 468)
        bridged = budget_backtest_errors(rows, amounts, bridge_months=2)
        self.assertAlmostEqual(bridged["1"]["mae_dollars"], 600 * (1.03 / 1.02 - 1))
        self.assertNotIn("annual_total", bridged)
        self.assertNotIn("12", bridged)
        # Missing categories cannot silently contribute zero error.
        self.assertEqual(budget_backtest_errors(rows[:-1], amounts).get("12"), None)

    def test_seasonal_repeat_uses_only_origin_history(self):
        series = make_wide_history()[CATEGORY_METRICS[0]]
        origin = series.index[-13]
        model = _fit_model("Seasonal repeat", series, origin)
        expected = series.loc[origin] * (series.loc[origin - pd.DateOffset(months=11)]
                                       / series.loc[origin - pd.DateOffset(months=12)])
        series.loc[origin + pd.DateOffset(months=1):] = 9999
        self.assertAlmostEqual(forecast_index(series, origin, 12, model).iloc[0], expected)

    def test_holdout_windows_are_chronological_and_forecast_is_twelve_months(self):
        wide = make_wide_history()

        bundle, report = train_forecast_bundle(wide, "data-hash")
        specification = report["prediction_specification"]
        self.assertEqual(specification["targets"], CATEGORY_METRICS)
        self.assertNotIn("CPI_All_Items", specification["targets"])
        self.assertEqual(specification["learned_features"],
                         ["lag_1", "lag_3", "lag_6", "month_sin", "month_cos"])
        validation_origin = pd.Timestamp(report["validation_origin"])
        test_origin = pd.Timestamp(report["test_origin"])
        latest = pd.Timestamp(report["latest_observation"])

        self.assertLess(validation_origin + pd.DateOffset(months=12), test_origin)
        self.assertEqual(test_origin + pd.DateOffset(months=12), latest)
        self.assertIn(bundle["selected_model"], report["test_diagnostics"])
        self.assertIn("1", report["test_mae_percentage_points_by_horizon"])
        self.assertIn("12", report["test_mae_percentage_points_by_horizon"])
        self.assertEqual(
            pd.Timestamp(report["test_one_month_window_end"]),
            latest,
        )
        forecast = forecast_budget_cpi(wide, bundle)
        self.assertEqual(len(forecast), 12)
        self.assertEqual(list(forecast.columns), CATEGORY_METRICS)
        self.assertEqual(set(report["selected_models_by_category"]), set(CATEGORY_METRICS))
        self.assertTrue(all(pd.Timestamp(d) + pd.DateOffset(months=12)
                            <= pd.Timestamp(report["test_origins"][0])
                            for d in report["validation_origins"]))
        # Test observations may change reported performance, never validation selection.
        altered = wide.copy()
        altered.loc[pd.Timestamp(report["test_origins"][0]) + pd.DateOffset(months=1):] *= 1.7
        _, changed_report = train_forecast_bundle(altered, "altered-data")
        self.assertEqual(report["selected_models_by_category"], changed_report["selected_models_by_category"])

    def test_forecast_does_not_require_imputing_a_distant_missing_month(self):
        wide = make_wide_history("2026-10-01")
        series = wide[CATEGORY_METRICS[0]].copy()
        origin = series.index.max()
        model = _fit_model("Ridge", series, origin)
        series.loc[pd.Timestamp("2025-11-01")] = np.nan

        forecast = forecast_index(series, origin, 12, model=model)

        self.assertEqual(len(forecast), 12)
        self.assertTrue(forecast.notna().all())

        series.loc[pd.Timestamp("2026-05-01")] = np.nan
        with self.assertRaisesRegex(ValueError, "2026-05"):
            forecast_index(series, origin, 12, model=model)


if __name__ == "__main__":
    unittest.main()
