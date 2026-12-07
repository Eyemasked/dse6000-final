from pathlib import Path

from fetch_bls_data import SERIES_MAP as STARTER_SERIES
from fetch_bls_data_expanded import EXTRA_SERIES as EXPANDED_SERIES


_REQUIRED_METRICS = {
    "CPI_All_Items",
    "CPI_Food",
    "CPI_Shelter",
    "CPI_Electricity",
    "CPI_Gasoline",
    "CPI_Motor_Vehicle_Insurance",
    "CPI_Medical_Care",
}

CPI_SERIES = {
    series_id: metric
    for series_id, metric in {**STARTER_SERIES, **EXPANDED_SERIES}.items()
    if metric in _REQUIRED_METRICS
}
CPI_SERIES["CUSR0000SETB01"] = "CPI_Gasoline"

CATEGORIES = [
    {
        "key": "shelter",
        "label": "Shelter / housing",
        "metric": "CPI_Shelter",
        "example_amount": 1500.0,
        "example_change": 4.0,
    },
    {
        "key": "food",
        "label": "Food (broad CPI)",
        "metric": "CPI_Food",
        "example_amount": 600.0,
        "example_change": 3.0,
    },
    {
        "key": "electricity",
        "label": "Electricity",
        "metric": "CPI_Electricity",
        "example_amount": 150.0,
        "example_change": 5.0,
    },
    {
        "key": "gasoline",
        "label": "Gasoline",
        "metric": "CPI_Gasoline",
        "example_amount": 200.0,
        "example_change": 6.0,
    },
    {
        "key": "vehicle_insurance",
        "label": "Vehicle insurance",
        "metric": "CPI_Motor_Vehicle_Insurance",
        "example_amount": 175.0,
        "example_change": 7.0,
    },
    {
        "key": "medical_care",
        "label": "Medical care",
        "metric": "CPI_Medical_Care",
        "example_amount": 250.0,
        "example_change": 4.0,
    },
]

CATEGORY_METRICS = [category["metric"] for category in CATEGORIES]
DATA_DIR = Path(__file__).resolve().parents[1] / "data"
CPI_PATH = DATA_DIR / "bls_budget_cpi.csv"
MANIFEST_PATH = DATA_DIR / "bls_budget_cpi_manifest.json"
FORECAST_PATH = DATA_DIR / "bls_budget_forecast.pkl"
FORECAST_REPORT_PATH = DATA_DIR / "bls_budget_forecast_report.json"
