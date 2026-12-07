import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import Dash, Input, Output, dash_table, dcc, html

from budget_estimator.calculations import (
    historical_estimates,
    projected_budget,
)
from budget_estimator.constants import (
    CATEGORIES,
    CATEGORY_METRICS,
    CPI_PATH,
    DATA_DIR,
)
from budget_estimator.data import load_cpi_bundle, sha256_file
from budget_estimator.forecasting import (
    budget_backtest_errors,
    forecast_budget_cpi,
    load_forecast_bundle,
)


_, wide_cpi, data_manifest = load_cpi_bundle(DATA_DIR, require_recent=True)
common_months = wide_cpi[CATEGORY_METRICS].dropna().index
latest_month = common_months.max()
if len(common_months) < 13:
    raise ValueError("At least 13 complete CPI months are needed to run the budget planner.")

current_month = pd.Timestamp.today().to_period("M").to_timestamp()
if current_month < latest_month:
    current_month = latest_month
projection_start = current_month + pd.offsets.MonthBegin(1)
months_to_current = (current_month.to_period("M") - latest_month.to_period("M")).n
projection_horizon = months_to_current + 12

reference_default = latest_month
comparison_default = latest_month
month_options = [
    {"label": month.strftime("%b %Y"), "value": month.strftime("%Y-%m-%d")}
    for month in common_months
]

forecast_bundle = None
forecast_report = None
forecast_unavailable = None
try:
    forecast_bundle, forecast_report = load_forecast_bundle(sha256_file(CPI_PATH))
except (FileNotFoundError, ValueError) as exc:
    forecast_unavailable = str(exc)
forecast_cpi = None
if forecast_bundle is not None:
    try:
        forecast_cpi = forecast_budget_cpi(
            wide_cpi,
            forecast_bundle,
            horizon=projection_horizon,
        )
    except ValueError as exc:
        forecast_unavailable = (
            "The saved model cannot produce a complete CPI path without filling "
            f"missing observations: {exc}"
        )

app = Dash(__name__, title="The Kitchen Table | Budget Planner")
server = app.server

px.defaults.template = "plotly_white"
px.defaults.color_discrete_sequence = px.colors.qualitative.Safe


def summary_cards(items):
    return html.Div(
        [
            html.Div(
                [html.Small(label), html.H3(value)],
                className="summary-card",
            )
            for label, value in items
        ],
        className="summary-grid",
    )


def empty_figure(title, message):
    figure = go.Figure()
    figure.update_layout(title=title, annotations=[{"text": message, "showarrow": False}])
    return figure


def format_change(value):
    rounded = round(float(value), 2)
    if rounded > 0:
        return f"+${rounded:,.2f}"
    if rounded < 0:
        return f"-${abs(rounded):,.2f}"
    return "$0.00"


historical_index = wide_cpi[CATEGORY_METRICS].div(
    wide_cpi.loc[pd.Timestamp("2015-12-01"), CATEGORY_METRICS]
).mul(100)
historical_index.columns = [category["label"] for category in CATEGORIES]
index_figure = px.line(
    historical_index,
    title="Budget-related CPI categories | Dec 2015 = 100",
    labels={"value": "Index (Dec 2015 = 100)", "date": "Month", "variable": "Category"},
)

if forecast_report is not None:
    diagnostics = pd.DataFrame(
        forecast_report["test_diagnostics"][forecast_report["selected_model"]]
    )
    diagnostics_figure = px.scatter(
        diagnostics,
        x="actual_change_pct",
        y="predicted_change_pct",
        color="metric",
        hover_data=["month"],
        title="Held-out CPI changes: predicted vs. actual",
        labels={
            "actual_change_pct": "Actual cumulative CPI change (%)",
            "predicted_change_pct": "Predicted cumulative CPI change (%)",
            "metric": "CPI category",
        },
    )
    values = diagnostics[["actual_change_pct", "predicted_change_pct"]].to_numpy().flatten()
    axis_min = float(values.min())
    axis_max = float(values.max())
    diagnostics_figure.add_trace(
        go.Scatter(
            x=[axis_min, axis_max],
            y=[axis_min, axis_max],
            mode="lines",
            name="Perfect prediction",
            line={"dash": "dash", "color": "#333333"},
        )
    )
else:
    diagnostics_figure = empty_figure(
        "Forecast evaluation",
        "Forecast diagnostics become available after the forecast training script runs.",
    )


app.layout = html.Div(
    [
        html.Header(
            [
                html.H1("THE KITCHEN TABLE"),
                html.H2("Plan a monthly budget"),
                html.P("Enter an example or your own values. Inputs are not saved."),
            ],
            className="hero",
        ),
        html.Div(
            [
                html.P(
                    f"Budget projections use the latest complete CPI month: "
                    f"{latest_month:%B %Y}. Source data retrieved "
                    f"{data_manifest['retrieved_at_utc']}."
                ),
                html.P(
                    f"The 12-month outlook begins {projection_start:%B %Y}. "
                    f"Entered expenses represent {current_month:%B %Y}; the "
                    "CPI projection estimates changes from that month."
                ),
                html.P(
                    "CPI estimates use national price indexes, not local prices or "
                    "your actual spending history. Food uses broad food CPI. "
                    "Take-home income is your own input and is held constant in "
                    "the outlook; no taxes are estimated."
                ),
                html.P(
                    "The prediction assumes the quantities you buy stay the same. "
                    "Actual bills can change for other reasons, and predictions "
                    "are uncertain."
                ),
                html.P(
                    "Housing follows broad shelter prices, not a mortgage payment or "
                    "lease renewal. Fixed mortgage principal and interest do not rise "
                    "with CPI. Utility usage, medical needs, and insurance renewals "
                    "can change bills independently of these price projections."
                ),
                html.P(
                    f"The latest data is {months_to_current} month(s) before the "
                    f"current month, so the final outlook month uses a "
                    f"{projection_horizon}-month CPI projection from the latest data. "
                    "Backtests cover horizons up to 12 months."
                    if projection_horizon > 12
                    else "Backtests cover horizons up to 12 months."
                ),
            ],
            className="notice",
        ),
        html.Section(
            [
                html.H3("Your monthly budget"),
                html.P(
                    "Enter monthly amounts for the six categories below. Other "
                    "household costs are not included, so results do not represent "
                    "a complete budget."
                ),
                html.Label("Monthly take-home income ($)"),
                dcc.Input(
                    id="monthly-income",
                    type="number",
                    min=0,
                    step=0.01,
                    value=None,
                    placeholder="Enter monthly net income",
                ),
                html.Label("Monthly savings / vacation target ($)"),
                dcc.Input(
                    id="monthly-savings",
                    type="number",
                    min=0,
                    step=0.01,
                    value=0,
                ),
                html.Button("Load illustrative example", id="load-example", n_clicks=0),
                dash_table.DataTable(
                    id="budget-input",
                    columns=[
                        {"name": "Expense category", "id": "label", "editable": False},
                        {
                            "name": "Monthly amount ($)",
                            "id": "amount",
                            "type": "numeric",
                            "editable": True,
                        },
                        {"name": "key", "id": "key"},
                    ],
                    data=[
                        {
                            "label": category["label"],
                            "key": category["key"],
                            "amount": 0,
                        }
                        for category in CATEGORIES
                    ],
                    hidden_columns=["key"],
                    editable=True,
                    style_table={"overflowX": "auto"},
                    style_cell={
                        "padding": "10px",
                        "textAlign": "left",
                        "whiteSpace": "normal",
                        "height": "auto",
                    },
                    style_header={"backgroundColor": "#e9eef4", "fontWeight": "bold"},
                    style_data_conditional=[
                        {
                            "if": {"column_id": column},
                            "backgroundColor": "#ffffff",
                            "color": "#172b3a",
                        }
                        for column in ("amount",)
                    ],
                ),
                html.Label("Historical reference month for entered amounts"),
                dcc.Dropdown(
                    month_options,
                    reference_default.strftime("%Y-%m-%d"),
                    id="historical-reference",
                    clearable=False,
                ),
                html.Label("Historical comparison month"),
                dcc.Dropdown(
                    month_options,
                    comparison_default.strftime("%Y-%m-%d"),
                    id="historical-comparison",
                    clearable=False,
                ),
                html.Div(id="forecast-status", role="status"),
            ],
            className="panel",
        ),
        html.Section(
            [
                html.H3("Budget results"),
                html.P(
                    "Results cover only the six selected categories. Amounts left "
                    "after selected expenses, including after a savings target, "
                    "must still cover any other household costs; they are not a "
                    "complete household surplus or shortfall."
                ),
                html.Div(id="budget-summary", className="summary-grid"),
                html.Div(id="budget-message", role="alert"),
                html.Div(id="category-predictions"),
                html.Div(
                    [
                        dcc.Graph(id="cpi-history"),
                        dcc.Graph(id="historical-basket"),
                        dcc.Graph(id="historical-contribution"),
                        dcc.Graph(id="monthly-cashflow"),
                        dcc.Graph(id="monthly-category-heatmap"),
                        dcc.Graph(id="category-composition"),
                        dcc.Graph(id="forecast-diagnostics"),
                    ],
                    className="chart-grid",
                ),
                html.P(
                    "A forecast estimates broad category price-index changes, not "
                    "your personal bills. "
                    "Selected expense categories are not a complete household budget."
                ),
            ],
            className="panel",
        ),
    ],
    className="page",
)


@app.callback(
    Output("budget-input", "data"),
    Output("monthly-income", "value"),
    Input("load-example", "n_clicks"),
    prevent_initial_call=True,
)
def load_example(n_clicks):
    if not n_clicks:
        return [
            {
                "label": category["label"],
                "key": category["key"],
                "amount": 0,
            }
            for category in CATEGORIES
        ], None
    rows = [
        {
            "label": category["label"],
            "key": category["key"],
            "amount": category["example_amount"],
        }
        for category in CATEGORIES
    ]
    return rows, 4500


@app.callback(
    Output("budget-summary", "children"),
    Output("budget-message", "children"),
    Output("forecast-status", "children"),
    Output("cpi-history", "figure"),
    Output("historical-basket", "figure"),
    Output("historical-contribution", "figure"),
    Output("monthly-cashflow", "figure"),
    Output("monthly-category-heatmap", "figure"),
    Output("category-composition", "figure"),
    Output("forecast-diagnostics", "figure"),
    Output("category-predictions", "children"),
    Input("budget-input", "data"),
    Input("monthly-income", "value"),
    Input("monthly-savings", "value"),
    Input("historical-reference", "value"),
    Input("historical-comparison", "value"),
)
def update_budget(rows, monthly_income, monthly_savings, reference_month, comparison_month):
    status = (
        html.P(f"Forecast unavailable: {forecast_unavailable}")
        if forecast_unavailable
        else html.P(f"Forecast method: {forecast_report['selected_model']} (backtested).")
    )
    if not forecast_unavailable and forecast_report.get("schema_version") == 3:
        selected = forecast_report["selected_model"]
        scores = forecast_report["test_mae_percentage_points_by_horizon"]
        status = html.Div([
            status,
            html.P(
                f"Historical test mean absolute CPI-change error on matched observations: "
                f"{scores['1'][selected]:.2f} percentage points next month; "
                f"{scores['12'][selected]:.2f} percentage points at month 12. "
                f"Month-12 scoring covers "
                f"{len(forecast_report['test_mae_by_category'][selected])} of "
                f"{len(CATEGORIES)} categories with complete observations. "
                "These category-average scores measure historical accuracy; "
                "the test results were not used to choose the method."
            ),
            html.Ul([
                html.Li(f"{category['label']}: " + forecast_report["operational_models_by_category"][category["metric"]])
                for category in CATEGORIES
            ]),
            html.P(
                "Missing recent observations prevented some selected models from running; "
                "affected categories use a disclosed no-price-change fallback. The "
                "historical scores evaluate validation-selected methods, not these live fallbacks."
                if forecast_report.get("operational_fallbacks") else
                "Each category uses its validation-selected method. Historical paths overlap; "
                "they are not independent samples or prospective accuracy guarantees."
            ),
        ])
    if not isinstance(rows, list) or len(rows) != len(CATEGORIES):
        error = "Keep all six expense categories in the budget table."
        return [], html.P(error), status, index_figure, *[
            empty_figure(title, error)
            for title in (
                "Historical basket comparison",
                "Historical expense change",
                "Monthly cash flow",
                "Monthly category comparison",
                "Monthly expense composition",
                "Forecast evaluation",
            )
        ], None

    history_figure = None
    contribution = None
    try:
        amounts = {row["key"]: row["amount"] for row in rows}
        for row, category in zip(rows, CATEGORIES):
            if row["key"] != category["key"]:
                raise ValueError("Do not reorder or remove budget category rows.")

        history = historical_estimates(
            amounts,
            wide_cpi,
            reference_month,
            comparison_month,
        )
        history_figure = px.bar(
            history,
            x="category",
            y=["entered", "estimated"],
            barmode="group",
            title="Entered basket vs. historical CPI estimate",
            labels={"value": "Dollars per month", "variable": "Basket"},
        )
        contribution = go.Figure(
            go.Waterfall(
                x=history["category"].tolist() + ["Total difference"],
                measure=["relative"] * len(history) + ["total"],
                y=history["difference"].tolist() + [0],
            )
        )
        contribution.update_layout(
            title="Contribution to historical basket change",
            yaxis_title="Dollars per month",
            showlegend=False,
        )

        if forecast_bundle is None or forecast_cpi is None:
            raise ValueError(forecast_unavailable or "Forecast model is unavailable.")
        baseline_month = current_month
        baseline_values = (
            wide_cpi.loc[current_month, CATEGORY_METRICS]
            if current_month == latest_month
            else forecast_cpi.loc[current_month, CATEGORY_METRICS]
        )
        future_cpi = forecast_cpi.loc[projection_start:]
        projection_label = forecast_report["selected_model"]

        detail, monthly = projected_budget(
            amounts,
            baseline_values,
            future_cpi,
            monthly_income=monthly_income,
            monthly_savings=monthly_savings or 0,
        )
    except (KeyError, TypeError, ValueError) as exc:
        error = str(exc)
        figures = [
            empty_figure(title, error)
            for title in (
                "Monthly cash flow",
                "Monthly category comparison",
                "Monthly expense composition",
                "Forecast evaluation",
            )
        ]
        return (
            [], html.P(error), status, index_figure,
            history_figure if history_figure is not None else empty_figure("Historical basket comparison", error),
            contribution if contribution is not None else empty_figure("Historical expense change", error),
            *figures, None,
        )

    cashflow = px.line(
        monthly,
        x="date",
        y=["expense", "income"] if monthly_income is not None else ["expense"],
        title=f"Monthly selected expenses and income | {projection_label}",
        labels={"value": "Dollars per month", "date": "Month", "variable": "Measure"},
    )
    if monthly_income is not None:
        cashflow.add_hline(y=monthly_income, line_dash="dash", annotation_text="Net income")
    cashflow.add_annotation(
        text=f"Projected from {baseline_month:%b %Y}",
        xref="paper",
        yref="paper",
        x=1,
        y=1,
        showarrow=False,
        xanchor="right",
    )

    heatmap_values = detail.pivot(index="category", columns="date", values="expense")
    heatmap = go.Figure(
        go.Heatmap(
            z=heatmap_values.values,
            x=[date.strftime("%b %Y") for date in heatmap_values.columns],
            y=heatmap_values.index,
            colorbar={"title": "Dollars/month"},
            colorscale="Cividis",
        )
    )
    heatmap.update_layout(
        title="Projected monthly expense by category",
        xaxis_title="Month",
        yaxis_title="Category",
    )

    composition = px.area(
        detail,
        x="date",
        y="expense",
        color="category",
        title=f"Selected expense composition | {projection_label}",
        labels={"expense": "Dollars per month", "date": "Month", "category": "Category"},
    )

    if forecast_report is not None:
        diagnostics = pd.DataFrame(
            forecast_report["test_diagnostics"][forecast_report["selected_model"]]
        )
        diagnostic_figure = px.scatter(
            diagnostics,
            x="actual_change_pct",
            y="predicted_change_pct",
            color="metric",
            hover_data=["month"],
            title="Held-out CPI changes: predicted vs. actual",
            labels={
                "actual_change_pct": "Actual cumulative CPI change (%)",
                "predicted_change_pct": "Predicted cumulative CPI change (%)",
                "metric": "CPI category",
            },
        )
        bounds = diagnostics[
            ["actual_change_pct", "predicted_change_pct"]
        ].to_numpy().flatten()
        diagnostic_figure.add_trace(
            go.Scatter(
                x=[float(bounds.min()), float(bounds.max())],
                y=[float(bounds.min()), float(bounds.max())],
                mode="lines",
                name="Perfect prediction",
                line={"dash": "dash", "color": "#333333"},
            )
        )
    else:
        diagnostic_figure = diagnostics_figure

    month_one = monthly.iloc[0]
    annual_expenses = float(monthly["expense"].sum())
    current_expenses = sum(float(value) for value in amounts.values())
    next_month_change = float(month_one["expense"]) - current_expenses
    annual_change = annual_expenses - 12 * current_expenses
    first_month_detail = detail.loc[detail["date"].eq(monthly.iloc[0]["date"])].set_index("key")
    final_month_detail = detail.loc[detail["date"].eq(monthly.iloc[-1]["date"])].set_index("key")
    predictions = []
    for category in CATEGORIES:
        key = category["key"]
        current_amount = float(amounts[key])
        first_amount = float(first_month_detail.at[key, "expense"])
        final_amount = float(final_month_detail.at[key, "expense"])
        predictions.append(
            {
                "category": category["label"],
                "current": f"${current_amount:,.2f}",
                "next_amount": f"${first_amount:,.2f}",
                "next_change": format_change(first_amount - current_amount),
                "final_amount": f"${final_amount:,.2f}",
                "final_change": format_change(final_amount - current_amount),
                "annual_change": format_change(float(detail.loc[detail["key"].eq(key), "expense"].sum()) - 12 * current_amount),
            }
        )
    rounded_change = round(next_month_change, 2)
    backtest = budget_backtest_errors(
        forecast_report["test_diagnostics"][forecast_report["selected_model"]],
        amounts,
        bridge_months=months_to_current,
    )
    if months_to_current == 0:
        rolling = budget_backtest_errors(
            forecast_report.get("test_one_month_diagnostics", {}).get(
                forecast_report["selected_model"], []), amounts,
        )
        if "1" in rolling:
            backtest["1"] = rolling["1"]
    error_labels = {"1": "Next month", "12": "12th month", "annual_total": "12-month total"}
    error_text = " ".join(
        f"{error_labels[key]}: ${value['mae_dollars']:,.2f} mean absolute error "
        f"across {value['origins']} held-out forecast origin(s)."
        for key, value in backtest.items()
    )
    uncertainty = html.P(
        "Historical forecast error for a basket with your entered amounts: " + error_text
        + " These are historical errors, not prediction intervals or guaranteed limits. "
        + ("Full-year error is unavailable for the publication-lag-adjusted horizon. "
           if "annual_total" not in backtest else "")
        if backtest else
        "Forecast uncertainty has not been quantified for this budget horizon; "
        "no calibrated prediction interval is available."
    )
    if rounded_change > 0:
        change_message = (
            f"Plan for a projected increase of ${rounded_change:,.2f} in selected expenses "
            f"in {month_one['date']:%B %Y} compared with your current month."
        )
    elif rounded_change < 0:
        change_message = (
            f"Selected expenses are projected to decrease by "
            f"${abs(rounded_change):,.2f} in {month_one['date']:%B %Y} "
            "compared with your current month."
        )
    else:
        change_message = (
            f"No change in selected expenses is projected to the nearest cent "
            f"for {month_one['date']:%B %Y} compared with your current month."
        )
    category_predictions = html.Div(
        [
            html.H3("Predicted expense changes by category"),
            html.P(change_message),
            html.P(
                f"Both changes compare each projected month with the amounts "
                f"entered for {current_month:%B %Y}. Zero amounts remain zero."
            ),
            uncertainty,
            dash_table.DataTable(
                columns=[
                    {"name": "Category", "id": "category"},
                    {"name": f"Current ({current_month:%b %Y})", "id": "current"},
                    {"name": f"Predicted ({month_one['date']:%b %Y})", "id": "next_amount"},
                    {"name": "Next-month change", "id": "next_change"},
                    {"name": f"Predicted ({monthly.iloc[-1]['date']:%b %Y})", "id": "final_amount"},
                    {"name": "12th-month change", "id": "final_change"},
                    {"name": "Additional cost across 12 months", "id": "annual_change"},
                ],
                data=predictions,
                style_table={"overflowX": "auto"},
                style_cell={"padding": "10px", "textAlign": "left", "minWidth": "120px"},
                style_header={"backgroundColor": "#e9eef4", "fontWeight": "bold"},
            ),
        ]
    )
    summary = [
        ("Selected monthly expenses", f"${current_expenses:,.2f}"),
        (f"Projected selected expenses — {month_one['date']:%b %Y}", f"${month_one['expense']:,.2f}"),
        ("Next-month change from current expenses", format_change(next_month_change)),
        ("12th-month change from current expenses", format_change(float(monthly.iloc[-1]["expense"]) - current_expenses)),
        ("12-month projected selected expenses", f"${annual_expenses:,.2f}"),
        ("12-month change vs. current monthly expenses × 12", format_change(annual_change)),
    ]
    if monthly_income is not None:
        summary.extend(
            [
                ("Next-month income minus selected expenses", f"${month_one['surplus']:+,.2f}"),
                (
                    "12-month income minus selected expenses",
                    f"${monthly['surplus'].sum():+,.2f}",
                ),
                (
                    "12-month income minus selected expenses and savings target",
                    f"${monthly['after_savings_target'].sum():+,.2f}",
                ),
            ]
        )
    insight = (
        f"Historical fixed-basket comparison: ${history['entered'].sum():,.2f} "
        f"at {pd.Timestamp(reference_month):%b %Y} becomes "
        f"${history['estimated'].sum():,.2f} at "
        f"{pd.Timestamp(comparison_month):%b %Y} using national CPI."
    )
    return (
        summary_cards(summary).children,
        html.P(insight),
        status,
        index_figure,
        history_figure,
        contribution,
        cashflow,
        heatmap,
        composition,
        diagnostic_figure,
        category_predictions,
    )
