import json
import math
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from budget_estimator.constants import (
    CATEGORY_METRICS,
    FORECAST_PATH,
    FORECAST_REPORT_PATH,
)


LAGS = (1, 3, 6)
CANDIDATES = ("No price change", "3-month trend", "6-month trend", "Damped 6-month trend",
              "Simple average", "Ridge", "Random Forest", "Seasonal repeat")
BASELINE = "Trailing 12-month trend"
SCHEMA_VERSION = 3


def prediction_specification():
    """Serializable model contract saved with each newly trained report."""
    return dict(
        documentation="BUDGET_FORECAST_MODELS.md",
        targets=list(CATEGORY_METRICS),
        reference_only=["CPI_All_Items"],
        frequency="monthly",
        learned_target="CPI[t] / CPI[t-1] - 1 (fractional monthly change)",
        forecast_output="Category CPI index levels; recursive monthly path",
        learned_features=[*(f"lag_{lag}" for lag in LAGS), "month_sin", "month_cos"],
        feature_definition="Own-category monthly change at t-1, t-3, t-6; sin/cos(2*pi*target_month/12)",
        requested_outlook_months=12,
        publication_lag="Forecast from latest common observed month through current month plus 12 months",
        expense_conversion="Entered current-month expense * forecast future CPI / forecast current-month CPI",
        models={
            BASELINE: dict(method="Compound arithmetic mean of last 12 monthly changes", required_index_levels=13),
            "No price change": dict(method="Hold origin index constant", required_index_levels=1),
            "3-month trend": dict(method="Compound geometric monthly growth over last 3 months", required_index_levels=4),
            "6-month trend": dict(method="Compound geometric monthly growth over last 6 months", required_index_levels=7),
            "Damped 6-month trend": dict(method="6-month geometric rate multiplied by 0.9**step before compounding", required_index_levels=7),
            "Simple average": dict(method="Equal mean of no-change and 3/6/12-month geometric trend index paths", required_index_levels=13),
            "Seasonal repeat": dict(method="Repeat monthly changes from 12 months earlier; recurse beyond year one"),
            "Ridge": dict(method="StandardScaler then Ridge", alpha=10, minimum_training_rows=36),
            "Random Forest": dict(method="RandomForestRegressor", n_estimators=100, min_samples_leaf=4,
                                  max_features=0.8, random_state=42, n_jobs=1, minimum_training_rows=36),
        },
    )


class SimpleForecast:
    """Small price-index benchmarks, fitted exclusively on observed history."""

    def __init__(self, name, history):
        self.name = name
        self.rates = {}
        windows = {"3-month trend": (3,), "6-month trend": (6,),
                   "Damped 6-month trend": (6,), "Simple average": (3, 6, 12)}
        for window in windows.get(name, ()):
            recent = history.astype(float).asfreq("MS").iloc[-window - 1:]
            if len(recent) != window + 1 or recent.isna().any() or recent.le(0).any():
                raise MissingLagError(f"{name} requires {window + 1} complete recent index levels.")
            self.rates[window] = float((recent.iloc[-1] / recent.iloc[0]) ** (1 / window) - 1)

    def path(self, value, horizon):
        steps = np.arange(1, horizon + 1)
        if self.name == "No price change":
            return np.full(horizon, value)
        if self.name == "Simple average":
            paths = [np.full(horizon, value)] + [value * (1 + r) ** steps for r in self.rates.values()]
            return np.mean(paths, axis=0)
        rate = next(iter(self.rates.values()))
        if self.name == "Damped 6-month trend":
            return value * np.cumprod(1 + rate * 0.9 ** steps)
        return value * (1 + rate) ** steps


class SeasonalRepeat:
    """Repeat last year's monthly price changes; never uses future observations."""

    def __init__(self, series):
        self.changes = series.astype(float).asfreq("MS").pct_change(fill_method=None)


class MissingLagError(ValueError):
    """A forecast needs a CPI observation that is absent from the source data."""


def supervised_features(series):
    series = series.astype(float).asfreq("MS")
    changes = series.pct_change(fill_method=None)
    frame = pd.DataFrame(index=series.index)
    frame["target"] = changes
    for lag in LAGS:
        frame[f"lag_{lag}"] = changes.shift(lag)
    frame["month_sin"] = np.sin(2 * np.pi * frame.index.month / 12)
    frame["month_cos"] = np.cos(2 * np.pi * frame.index.month / 12)
    frame = frame.dropna()
    return frame.drop(columns="target"), frame["target"]


def _new_estimator(name):
    if name == "Ridge":
        return make_pipeline(StandardScaler(), Ridge(alpha=10))
    if name == "Random Forest":
        return RandomForestRegressor(
            n_estimators=100,
            min_samples_leaf=4,
            max_features=0.8,
            random_state=42,
            n_jobs=1,
        )
    raise ValueError(f"Unknown forecast model: {name}")


def _fit_model(name, series, cutoff):
    history = series.loc[:cutoff]
    if name in CANDIDATES[:5]:
        return SimpleForecast(name, history)
    if name == "Seasonal repeat":
        return SeasonalRepeat(history)
    features, target = supervised_features(history)
    if len(features) < 36:
        raise ValueError(f"Not enough monthly observations to train {name}.")
    estimator = _new_estimator(name)
    estimator.fit(features, target)
    return estimator


def _trailing_trend(series, origin):
    changes = series.loc[:origin].astype(float).asfreq("MS").pct_change(fill_method=None)
    start = origin - pd.DateOffset(months=11)
    recent = changes.loc[start:origin]
    if len(recent) != 12 or recent.isna().any():
        raise MissingLagError("The trend baseline requires 12 complete monthly CPI changes.")
    return float(recent.mean())


def forecast_index(series, origin, horizon, model=None):
    series = series.astype(float).asfreq("MS")
    origin = pd.Timestamp(origin).to_period("M").to_timestamp()
    if origin not in series.index or not math.isfinite(float(series.loc[origin])) or series.loc[origin] <= 0:
        raise ValueError(f"No positive CPI value is available at forecast origin {origin:%Y-%m}.")
    if horizon < 1:
        raise ValueError("Forecast horizon must be at least one month.")

    if isinstance(model, SimpleForecast):
        return pd.Series(model.path(float(series.loc[origin]), horizon),
                         index=pd.date_range(origin + pd.offsets.MonthBegin(1), periods=horizon, freq="MS"),
                         name=series.name, dtype=float)

    changes = series.loc[:origin].pct_change(fill_method=None)
    predicted_changes = {}
    index_value = float(series.loc[origin])
    predictions = {}

    for month_number in range(1, horizon + 1):
        target_month = origin + pd.DateOffset(months=month_number)
        if model is None:
            rate = _trailing_trend(series, origin)
        elif isinstance(model, SeasonalRepeat):
            lag_month = target_month - pd.DateOffset(months=12)
            rate = predicted_changes.get(lag_month, model.changes.get(lag_month))
            if rate is None or pd.isna(rate):
                raise MissingLagError(f"Missing seasonal CPI change for {lag_month:%Y-%m}.")
        else:
            features = {}
            for lag in LAGS:
                lag_month = target_month - pd.DateOffset(months=lag)
                rate_value = predicted_changes.get(lag_month, changes.get(lag_month))
                if rate_value is None or pd.isna(rate_value):
                    raise MissingLagError(
                        f"Missing lagged CPI change for {lag_month:%Y-%m}; "
                        "the forecast cannot be calculated without imputation."
                    )
                features[f"lag_{lag}"] = float(rate_value)
            features["month_sin"] = math.sin(2 * math.pi * target_month.month / 12)
            features["month_cos"] = math.cos(2 * math.pi * target_month.month / 12)
            rate = float(model.predict(pd.DataFrame([features]))[0])

        if not math.isfinite(rate) or rate <= -1:
            raise ValueError(f"Forecast returned an invalid CPI change for {target_month:%Y-%m}.")
        predicted_changes[target_month] = rate
        index_value *= 1 + rate
        predictions[target_month] = index_value

    return pd.Series(predictions, name=series.name, dtype=float)


def _score_models(wide, origin, horizon, names=None):
    scores = {}
    category_scores = {}
    diagnostics = {}
    forecast_months = pd.date_range(
        origin + pd.offsets.MonthBegin(1),
        periods=horizon,
        freq="MS",
    )

    for name in names or (BASELINE, *CANDIDATES):
        errors = []
        per_category = {}
        model_diagnostics = []
        for metric in CATEGORY_METRICS:
            series = wide[metric].astype(float).asfreq("MS")
            if origin not in series.index or pd.isna(series.loc[origin]) or series.loc[origin] <= 0:
                continue
            model = None if name == BASELINE else _fit_model(name, series, origin)
            try:
                predicted = forecast_index(series, origin, horizon, model=model)
            except MissingLagError:
                continue
            actual = series.reindex(forecast_months)
            valid = actual.notna()
            if not valid.all():
                continue
            actual_change = actual.loc[valid] / float(series.loc[origin]) - 1
            predicted_change = predicted.loc[valid].div(float(series.loc[origin])) - 1
            absolute_errors = (actual_change - predicted_change).abs()
            category_mae = float(absolute_errors.iloc[-1] * 100)
            per_category[metric] = category_mae
            errors.append(float(absolute_errors.iloc[-1]))
            model_diagnostics.extend(
                {
                    "metric": metric,
                    "origin": origin.strftime("%Y-%m-%d"),
                    "horizon": (date.to_period("M") - origin.to_period("M")).n,
                    "month": date.strftime("%Y-%m-%d"),
                    "actual_change_pct": float(actual_change.loc[date] * 100),
                    "predicted_change_pct": float(predicted_change.loc[date] * 100),
                }
                for date in actual_change.index
            )
        if not errors:
            raise ValueError(f"No complete actual CPI observations to score {name}.")
        scores[name] = float(np.mean(errors) * 100)
        category_scores[name] = per_category
        diagnostics[name] = model_diagnostics
    # Compare identical category coverage across every candidate.
    shared = set.intersection(*(set(values) for values in category_scores.values()))
    if not shared:
        raise ValueError("No shared complete category coverage for forecast comparison.")
    for name in scores:
        category_scores[name] = {k: v for k, v in category_scores[name].items() if k in shared}
        scores[name] = float(np.mean(list(category_scores[name].values())))
        diagnostics[name] = [row for row in diagnostics[name] if row["metric"] in shared]
    return scores, category_scores, diagnostics


def _score_one_month_window(wide, first_origin, periods=12, names=None):
    diagnostics = {name: [] for name in names or (BASELINE, *CANDIDATES)}
    for offset in range(periods):
        origin = first_origin + pd.DateOffset(months=offset)
        _, _, month_diagnostics = _score_models(wide, origin, horizon=1, names=names)
        for name, rows in month_diagnostics.items():
            diagnostics[name].extend(rows)

    scores = {}
    category_scores = {}
    for name, rows in diagnostics.items():
        frame = pd.DataFrame(rows)
        if frame.empty:
            raise ValueError(f"No one-month observations are available to score {name}.")
        frame["absolute_error"] = (
            frame["actual_change_pct"] - frame["predicted_change_pct"]
        ).abs()
        scores[name] = float(frame["absolute_error"].mean())
        category_scores[name] = (
            frame.groupby("metric")["absolute_error"].mean().to_dict()
        )
    return scores, category_scores, diagnostics


def _rolling_twelve_month_scores(wide, origins, names=None):
    results = [_score_models(wide, origin, 12, names=names) for origin in origins]
    model_names = results[0][0]
    return (
        {name: float(np.mean([r[0][name] for r in results])) for name in model_names},
        {name: {metric: float(np.mean([r[1][name][metric] for r in results
                                      if metric in r[1][name]]))
                for metric in CATEGORY_METRICS
                if any(metric in r[1][name] for r in results)} for name in model_names},
        {name: [row for r in results for row in r[2][name]] for name in model_names},
    )


def budget_backtest_errors(rows, amounts, bridge_months=0):
    """Reweight complete held-out paths using today's basket, without saving inputs.

    When CPI publication lags, divide both paths by their own bridge-month
    level. Do not represent untested horizons as measured performance.
    """
    from budget_estimator.constants import CATEGORIES

    frame = pd.DataFrame(rows)
    required = {"origin", "horizon", "metric", "actual_change_pct", "predicted_change_pct"}
    if frame.empty or not required.issubset(frame.columns):
        return {}
    weights = {c["metric"]: float(amounts[c["key"]]) for c in CATEGORIES}
    if any(not math.isfinite(v) or v < 0 for v in weights.values()):
        raise ValueError("Budget weights must be finite and nonnegative.")
    errors = {}
    annual = []
    for _, path in frame.groupby("origin"):
        if path.duplicated(["horizon", "metric"]).any():
            raise ValueError("Duplicate backtest category/horizon observations.")
        actual = path.pivot(index="horizon", columns="metric", values="actual_change_pct") / 100 + 1
        predicted = path.pivot(index="horizon", columns="metric", values="predicted_change_pct") / 100 + 1
        actual.loc[0] = 1.0
        predicted.loc[0] = 1.0
        if bridge_months not in actual.index:
            continue
        actual = actual.reindex(columns=weights)
        predicted = predicted.reindex(columns=weights)
        normalized = (predicted.div(predicted.loc[bridge_months])
                      - actual.div(actual.loc[bridge_months])).mul(pd.Series(weights))
        # Require every category: summing with skipna would hide missing costs.
        dollars = normalized.sum(axis=1, min_count=len(weights))
        for horizon in (1, 12):
            value = dollars.get(bridge_months + horizon, np.nan)
            if pd.notna(value):
                errors.setdefault(str(horizon), []).append(abs(float(value)))
        annual_path = dollars.reindex(range(bridge_months + 1, bridge_months + 13))
        if annual_path.notna().all():
            annual.append(abs(float(annual_path.sum())))
    result = {key: {"mae_dollars": float(np.mean(values)), "origins": len(values)}
              for key, values in errors.items()}
    if annual:
        result["annual_total"] = {"mae_dollars": float(np.mean(annual)), "origins": len(annual)}
    return result


def _forecast_named(series, origin, horizon, name):
    model = None if name == BASELINE else _fit_model(name, series, origin)
    return forecast_index(series, origin, horizon, model=model)


def evaluate_origins(wide, origins, names):
    """Preserve endpoint observations even when an intermediate actual is absent."""
    rows, exclusions = [], []
    for origin in origins:
        for metric in CATEGORY_METRICS:
            series = wide[metric].astype(float).asfreq("MS")
            for name in names:
                try:
                    predicted = _forecast_named(series, origin, 12, name)
                except ValueError as exc:
                    exclusions.append(dict(origin=str(origin.date()), metric=metric, model=name,
                                           reason=str(exc)))
                    continue
                for horizon, (date, value) in enumerate(predicted.items(), 1):
                    actual = series.get(date, np.nan)
                    if pd.isna(actual):
                        exclusions.append(dict(origin=str(origin.date()), metric=metric, model=name,
                                               horizon=horizon, reason="Missing actual target index"))
                        continue
                    rows.append(dict(origin=str(origin.date()), metric=metric, model=name,
                                     horizon=horizon, month=str(date.date()),
                                     actual_change_pct=float((actual / series.loc[origin] - 1) * 100),
                                     predicted_change_pct=float((value / series.loc[origin] - 1) * 100)))
    return rows, exclusions


def _summarize_rows(rows, horizon):
    endpoint = [row for row in rows if row["horizon"] == horizon]
    per_category = {}
    for metric in CATEGORY_METRICS:
        errors = [abs(r["predicted_change_pct"] - r["actual_change_pct"])
                  for r in endpoint if r["metric"] == metric]
        if errors:
            per_category[metric] = float(np.mean(errors))
    # Equal category weighting, independent of how many origins survived per category.
    score = float(np.mean(list(per_category.values()))) if per_category else None
    return score, per_category, len(endpoint)


def train_forecast_bundle(wide, data_sha256):
    common = wide[CATEGORY_METRICS].dropna()
    if len(common) < 108:
        raise ValueError("At least nine years of complete CPI months are required for rolling evaluation.")
    latest = common.index.max()
    # Validation targets end before the first test target. Overlapping test paths
    # are reported as origins, never independent statistical samples.
    validation_origins = list(wide.index[48::6][wide.index[48::6] <= latest - pd.DateOffset(months=36)])
    test_origins = list(pd.date_range(latest - pd.DateOffset(months=24),
                                     latest - pd.DateOffset(months=12), freq="MS"))
    names = (BASELINE, *CANDIDATES)
    validation_rows, validation_exclusions = evaluate_origins(wide, validation_origins, names)
    selected = {}
    selection_evidence = {}
    for metric in CATEGORY_METRICS:
        eligible = []
        evidence = {}
        baseline = {(r["origin"], r["horizon"]): r for r in validation_rows
                    if r["metric"] == metric and r["model"] == BASELINE}
        for name in CANDIDATES:
            candidate = {(r["origin"], r["horizon"]): r for r in validation_rows
                         if r["metric"] == metric and r["model"] == name}
            comparisons = {}
            for horizon in (1, 12):
                keys = sorted(k for k in baseline.keys() & candidate.keys() if k[1] == horizon)
                comparisons[str(horizon)] = dict(
                    origins=len(keys),
                    baseline_mae=float(np.mean([abs(baseline[k]["predicted_change_pct"] - baseline[k]["actual_change_pct"])
                                                 for k in keys])) if keys else None,
                    candidate_mae=float(np.mean([abs(candidate[k]["predicted_change_pct"] - candidate[k]["actual_change_pct"])
                                                  for k in keys])) if keys else None)
            evidence[name] = comparisons
            if all(v["origins"] >= 3 and v["candidate_mae"] < 0.95 * v["baseline_mae"]
                   for v in comparisons.values()):
                eligible.append(name)
        selected[metric] = min(eligible, key=lambda n: evidence[n]["12"]["candidate_mae"]) if eligible else BASELINE
        selection_evidence[metric] = evidence

    # Freeze category choices before inspecting test outcomes.
    test_rows, test_exclusions = evaluate_origins(wide, test_origins, tuple(dict.fromkeys((BASELINE, "Ridge", *selected.values()))))
    label = "Category-specific models"
    selected_rows = [r for r in test_rows if r["model"] == selected[r["metric"]]]
    baseline_rows = [r for r in test_rows if r["model"] == BASELINE]
    previous_rows = [r for r in test_rows if r["model"] == "Ridge"]
    key = lambda r: (r["origin"], r["metric"], r["horizon"])
    shared = ({key(r) for r in selected_rows} & {key(r) for r in baseline_rows}
              & {key(r) for r in previous_rows})
    paired = {label: [r for r in selected_rows if key(r) in shared],
              BASELINE: [r for r in baseline_rows if key(r) in shared],
              "Previous global Ridge": [r for r in previous_rows if key(r) in shared]}
    available = {label: selected_rows, BASELINE: baseline_rows}
    test_scores, test_categories, test_counts = {}, {}, {}
    validation_scores, validation_categories = {}, {}
    for horizon in (1, 12):
        test_scores[str(horizon)], test_categories[str(horizon)], test_counts[str(horizon)] = {}, {}, {}
        validation_scores[str(horizon)], validation_categories[str(horizon)] = {}, {}
        for name, rows in paired.items():
            score, categories, count = _summarize_rows(rows, horizon)
            test_scores[str(horizon)][name] = score
            test_categories[str(horizon)][name] = categories
            test_counts[str(horizon)][name] = count
        for name in names:
            score, categories, _ = _summarize_rows([r for r in validation_rows if r["model"] == name], horizon)
            validation_scores[str(horizon)][name] = score
            validation_categories[str(horizon)][name] = categories
    fitted, operational, fallbacks = {}, {}, {}
    for metric in CATEGORY_METRICS:
        name = selected[metric]
        try:
            _forecast_named(wide[metric], latest, 14, name)
        except ValueError as exc:
            fallbacks[metric] = dict(selected=name, fallback="No price change", reason=str(exc))
            name = "No price change"
        operational[metric] = name
        if name != BASELINE:
            fitted[metric] = _fit_model(name, wide[metric], latest)
    report = dict(
        schema_version=SCHEMA_VERSION, data_sha256=data_sha256,
        prediction_specification=prediction_specification(),
        latest_observation=str(latest.date()), selected_model=label,
        selected_models_by_category=selected, operational_models_by_category=operational,
        operational_fallbacks=fallbacks,
        selection_basis="Validation only; >=3 paired origins and >=5% improvement at both endpoints",
        metric_definition="Equal-category mean absolute endpoint CPI-change error, percentage points; paired coverage",
        validation_origins=[str(d.date()) for d in validation_origins],
        validation_origin=str(validation_origins[-1].date()),
        validation_one_month_window_end=str((validation_origins[-1] + pd.DateOffset(months=12)).date()),
        test_origins=[str(d.date()) for d in test_origins],
        test_origin=str(test_origins[-1].date()), test_one_month_window_end=str(latest.date()),
        horizon_months=12,
        validation_mae_percentage_points_by_horizon=validation_scores,
        validation_mae_by_category_by_horizon=validation_categories,
        validation_selection_evidence=selection_evidence,
        test_mae_percentage_points_by_horizon=test_scores,
        test_mae_by_category_by_horizon=test_categories,
        test_mae_percentage_points=test_scores["12"], test_mae_by_category=test_categories["12"],
        test_observation_counts_by_horizon=test_counts,
        test_diagnostics=available,
        test_one_month_diagnostics={name: [r for r in rows if r["horizon"] == 1] for name, rows in available.items()},
        validation_exclusions=validation_exclusions, test_exclusions=test_exclusions,
        ml_model_accepted=any(name in ("Ridge", "Random Forest") for name in selected.values()),
        candidate_accepted=any(name != BASELINE for name in selected.values()),
        limitations=["Overlapping rolling paths are not independent samples",
                     "The previously inspected test era is a historical comparison, not prospective confirmation",
                     "No calibrated prediction intervals; no missing observations imputed",
                     "Live fallback choices are separate from validation-selected model test scores"],
    )
    bundle = dict(schema_version=SCHEMA_VERSION, data_sha256=data_sha256, origin=str(latest.date()),
                  selected_model=label, selected_models_by_category=operational, models=fitted)
    return bundle, report


def forecast_budget_cpi(wide, bundle, horizon=12):
    origin = pd.Timestamp(bundle["origin"])
    forecasts = {}
    for metric in CATEGORY_METRICS:
        model = bundle["models"].get(metric)
        if bundle.get("schema_version") == SCHEMA_VERSION:
            name = bundle["selected_models_by_category"][metric]
            if name != BASELINE and model is None:
                raise ValueError(f"Missing saved {name} model for {metric}; retrain the forecast.")
        forecasts[metric] = forecast_index(
            wide[metric],
            origin,
            horizon,
            model=model,
        )
    return pd.DataFrame(forecasts).sort_index()


def load_forecast_bundle(data_sha256, data_dir=None):
    model_path = FORECAST_PATH if data_dir is None else Path(data_dir) / FORECAST_PATH.name
    report_path = FORECAST_REPORT_PATH if data_dir is None else Path(data_dir) / FORECAST_REPORT_PATH.name
    if not model_path.is_file() or not report_path.is_file():
        raise FileNotFoundError(
            "Budget forecast artifact is missing. Run "
            "`python train_budget_forecast.py` after fetching CPI data."
        )
    with model_path.open("rb") as source:
        bundle = pickle.load(source)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if bundle.get("schema_version") != SCHEMA_VERSION or report.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Forecast evaluation format changed. Run `python train_budget_forecast.py` again.")
    if bundle.get("data_sha256") != data_sha256 or report.get("data_sha256") != data_sha256:
        raise ValueError(
            "Budget forecast was trained on different CPI data. "
            "Run `python train_budget_forecast.py` again."
        )
    return bundle, report
