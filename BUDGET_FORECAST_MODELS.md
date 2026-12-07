# Budget CPI forecast models and prediction targets

The estimator predicts monthly category CPI paths and applies their ratios to the user's entered expenses. Each category is modeled separately from its own historical index. Implementation: `budget_estimator/forecasting.py`; model schema: 3. Newly trained reports include a machine-readable `prediction_specification` alongside selected and operational methods.

## Attributes being predicted

| Expense category | Prediction attribute | BLS series ID |
|---|---|---|
| Shelter / housing | `CPI_Shelter` | `CUSR0000SAH1` |
| Broad food | `CPI_Food` | `CUSR0000SAF1` |
| Electricity | `CPI_Electricity` | `CUSR0000SEHF01` |
| Gasoline | `CPI_Gasoline` | `CUSR0000SETB01` |
| Vehicle insurance | `CPI_Motor_Vehicle_Insurance` | `CUSR0000SETE` |
| Medical care | `CPI_Medical_Care` | `CUSR0000SAM` |

These are the configured national seasonally adjusted CPI-U series. `CPI_All_Items` (`CUSR0000SA0`) is downloaded and validated as reference data; it is neither a forecast target nor an input feature for these models. Income, wages, consumption, savings, and individual bills are not learned targets.

For Ridge and Random Forest, the supervised target is the fractional monthly change `CPI[t] / CPI[t-1] - 1`. Predictors are the same category's monthly changes at `t-1`, `t-3`, and `t-6`, plus `sin(2*pi*month/12)` and `cos(2*pi*month/12)` for the target calendar month. Training drops rows with missing features or targets and requires at least 36 usable rows. No cross-category, income, or personal expense attributes enter training.

Every method returns future index levels. Learned methods predict one month at a time and use previous predictions as lag inputs for later steps. Index levels are reconstructed by compounding monthly changes. Forecasts with nonfinite changes or a change of -100% or lower fail validation.

## Candidate methods

| Method | Calculation and requirements |
|---|---|
| Trailing 12-month trend baseline | Arithmetic mean of the last 12 observed monthly changes, compounded at a constant rate; requires 13 consecutive valid index levels. |
| No price change | Hold the positive origin index constant. |
| 3-month trend | Geometric monthly growth between origin and three months earlier, compounded; requires four consecutive valid levels. |
| 6-month trend | Same calculation over six months; requires seven consecutive valid levels. |
| Damped 6-month trend | Multiply the six-month geometric rate by `0.9**step` at each future step before compounding. |
| Simple average | Equal average of four index paths: no change and geometric 3-, 6-, and 12-month trends. Requires 13 consecutive valid levels. |
| Ridge | Standardize the five predictors, then fit Ridge regression with `alpha=10`. |
| Random Forest | 100 trees, minimum leaf size 4, `max_features=0.8`, random seed 42, one worker. Uses the same five predictors as Ridge. |
| Seasonal repeat | Reuse the monthly change from 12 months before each target month. Required prior-year changes must exist; beyond the first year, reuse predicted changes. |

Model settings are fixed in code; no hyperparameter search is performed.

## Selection and evaluation

Training requires at least 108 complete category months. The origin for live forecasts is the latest month containing all six categories. Validation origins start at the 49th monthly index position, then occur every six months through at most 36 months before the live origin. Validation targets finish before test targets begin.

For each category, compare each candidate with the trailing-trend baseline at horizons 1 and 12, using matched origin/target observations. A candidate must have at least three matched origins at each endpoint and MAE strictly below 95% of the baseline MAE at both endpoints. Among eligible candidates, select the lowest month-12 validation MAE; otherwise retain the baseline. Choices are frozen before test scoring.

Test origins are monthly from 24 months through 12 months before the live origin. The report compares selected methods, the baseline, and the former global Ridge using shared origin/category/horizon coverage. Errors measure endpoint CPI changes relative to the origin, in percentage points. Aggregate MAE weights categories equally. A missing intermediate actual does not remove a valid endpoint; annual-total budget errors require complete intervening paths. Exclusions and per-category coverage are saved.

Overlapping test paths are not independent samples. This historical period has already been inspected, so its results do not establish prospective accuracy. No calibrated prediction intervals are produced.

## Operational methods and household estimates

Before saving models, training checks a 14-month path for each selected method. A failure produces an explicit no-change fallback with its reason. The pipeline then checks the complete live path through the current month plus 12 months and rejects invalid/nonpositive outputs before publication. The report distinguishes `selected_models_by_category`, `operational_models_by_category`, and `operational_fallbacks`. Historical selected-method scores do not measure live fallback accuracy.

The app forecasts across the publication lag to the current input month, then calculates:

`future category expense = entered current-month expense * future forecast CPI / current-month forecast CPI`

It reports next-month and month-12 expense changes and cumulative cost across the following 12 months. Income and any savings target are user inputs held constant. These fixed-basket price estimates do not model consumption changes, contract terms, fixed mortgage payments, or actual personal bills.

Read the newly generated `data/bls_budget_forecast_report.json` for the methods actually selected in that run and their fallback reasons. The model list above describes available methods, not permanent winners. Existing report snapshots remain unchanged until retraining. See [quality rules](BUDGET_DATA_QUALITY.md) for source validation and publication controls.
