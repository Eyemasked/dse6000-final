"""Paycheck vs. Price Tag dashboard, split into one module per concern.

    data.py             load and clean every BLS dataset (runs once at startup)
    model.py            train and compare the county wage models (Task 5)
    style.py            colors, shared styles and the chart/table/card helpers
    overview.py         "Overview" tab: introduction, research questions, findings, data preparation
    cost_of_living.py   "Cost of Living" tab
    paychecks.py        "Paychecks" tab, including Metro Detroit
    where_we_work.py    "Wages by Place & Job" tab: county wages, Task 3, occupations, wage predictor
    budget_planner.py   "Budget Planner" tab

inflation_dashboard_v7.py (in the project root) assembles these into the app.
"""
