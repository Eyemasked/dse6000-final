"""The Kitchen Table dashboard, split into one module per concern.

    data.py             load and clean every BLS dataset (runs once at startup)
    model.py            train and compare the county wage models (Task 5)
    style.py            colors, shared styles and the chart/table/card helpers
    cost_of_living.py   "Cost of Living" tab
    paychecks.py        "Paychecks" tab, including Metro Detroit
    where_we_work.py    "Where We Work" tab: county wages, Task 3, occupations, wage predictor
    budget_planner.py   "Budget Planner" tab
    about.py            executive summary, research questions and data-preparation notes

inflation_dashboard_v7.py (in the project root) assembles these into the app.
"""
