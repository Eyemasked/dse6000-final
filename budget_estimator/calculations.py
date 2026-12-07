import math
from collections.abc import Mapping

import pandas as pd

from budget_estimator.constants import CATEGORIES, CATEGORY_METRICS


def _validate_amounts(amounts):
    expected = {category["key"] for category in CATEGORIES}
    if set(amounts) != expected:
        raise ValueError(f"Expected expense values for: {sorted(expected)}.")
    clean = {}
    for key, raw_value in amounts.items():
        value = float(raw_value)
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"{key} must be a finite, nonnegative amount.")
        clean[key] = value
    return clean


def historical_estimates(amounts: Mapping, wide_cpi, reference_month, comparison_month):
    amounts = _validate_amounts(amounts)
    reference_month = pd.Timestamp(reference_month).to_period("M").to_timestamp()
    comparison_month = pd.Timestamp(comparison_month).to_period("M").to_timestamp()
    rows = []

    for category in CATEGORIES:
        metric = category["metric"]
        try:
            reference_cpi = float(wide_cpi.at[reference_month, metric])
            comparison_cpi = float(wide_cpi.at[comparison_month, metric])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                f"No usable {metric} CPI value for both selected months."
            ) from exc
        if not math.isfinite(reference_cpi) or not math.isfinite(comparison_cpi):
            raise ValueError(f"{metric} CPI is missing for a selected month.")
        if reference_cpi <= 0 or comparison_cpi <= 0:
            raise ValueError(f"{metric} CPI values must be positive.")

        entered = amounts[category["key"]]
        estimated = entered * comparison_cpi / reference_cpi
        rows.append(
            {
                "category": category["label"],
                "key": category["key"],
                "metric": metric,
                "entered": entered,
                "estimated": estimated,
                "difference": estimated - entered,
            }
        )
    return pd.DataFrame(rows)


def scenario_cpi_path(wide_cpi, baseline_month, annual_changes, horizon=12):
    if horizon < 1:
        raise ValueError("Projection horizon must be at least one month.")
    baseline_month = pd.Timestamp(baseline_month).to_period("M").to_timestamp()
    if baseline_month not in wide_cpi.index:
        raise ValueError("The selected CPI baseline month is unavailable.")

    expected = set(CATEGORY_METRICS)
    if set(annual_changes) != expected:
        raise ValueError(f"Scenario rates must be supplied for: {sorted(expected)}.")
    rates = {}
    for metric, raw_rate in annual_changes.items():
        rate = float(raw_rate)
        if not math.isfinite(rate) or rate < -100:
            raise ValueError(f"{metric} scenario change must be finite and at least -100%.")
        rates[metric] = rate

    baseline = wide_cpi.loc[baseline_month, list(CATEGORY_METRICS)].astype(float)
    if baseline.isna().any() or baseline.le(0).any():
        raise ValueError("The selected CPI baseline month is incomplete.")

    months = pd.date_range(
        baseline_month + pd.offsets.MonthBegin(1),
        periods=horizon,
        freq="MS",
        name="date",
    )
    path = pd.DataFrame(index=months)
    for metric, rate in rates.items():
        path[metric] = [
            baseline[metric] * ((1 + rate / 100) ** (month_number / 12))
            for month_number in range(1, horizon + 1)
        ]
    return path


def projected_budget(amounts, baseline_cpi, projected_cpi, monthly_income=None, monthly_savings=0):
    amounts = _validate_amounts(amounts)
    monthly_savings = float(monthly_savings)
    if not math.isfinite(monthly_savings) or monthly_savings < 0:
        raise ValueError("Monthly savings target must be finite and nonnegative.")
    if monthly_income is not None:
        monthly_income = float(monthly_income)
        if not math.isfinite(monthly_income) or monthly_income < 0:
            raise ValueError("Monthly take-home income must be finite and nonnegative.")

    baseline_cpi = pd.Series(baseline_cpi, dtype=float)
    if set(baseline_cpi.index) != set(CATEGORY_METRICS):
        raise ValueError("Baseline CPI does not contain every budget category.")
    if baseline_cpi.isna().any() or baseline_cpi.le(0).any():
        raise ValueError("Baseline CPI values must be complete and positive.")
    if not set(CATEGORY_METRICS).issubset(projected_cpi.columns):
        raise ValueError("Projected CPI is missing one or more budget categories.")
    if projected_cpi.empty or projected_cpi[CATEGORY_METRICS].isna().any().any():
        raise ValueError("Projected CPI contains missing category/month values.")
    if projected_cpi[CATEGORY_METRICS].le(0).any().any():
        raise ValueError("Projected CPI values must be positive.")

    rows = []
    for date, cpi_row in projected_cpi.iterrows():
        month_expenses = {}
        for category in CATEGORIES:
            metric = category["metric"]
            expense = amounts[category["key"]] * cpi_row[metric] / baseline_cpi[metric]
            month_expenses[category["key"]] = expense
            rows.append(
                {
                    "date": date,
                    "category": category["label"],
                    "key": category["key"],
                    "expense": expense,
                }
            )

    details = pd.DataFrame(rows)
    monthly = details.groupby("date", as_index=False)["expense"].sum()
    monthly["income"] = monthly_income
    monthly["surplus"] = (
        monthly_income - monthly["expense"]
        if monthly_income is not None
        else float("nan")
    )
    monthly["after_savings_target"] = (
        monthly["surplus"] - monthly_savings
        if monthly_income is not None
        else float("nan")
    )
    return details, monthly
