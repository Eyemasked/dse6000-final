# Kitchen Table Budget Estimator

## Status and purpose

### Data quality and model documentation December 7 2026

The current source quality contract is [BUDGET_DATA_QUALITY.md](BUDGET_DATA_QUALITY.md). Forecast targets, features, candidate methods, selection and operational fallbacks are documented in [BUDGET_FORECAST_MODELS.md](BUDGET_FORECAST_MODELS.md). These describe the current schema-3 implementation and supersede older model descriptions below. New training reports include prediction specifications; quality reports include versioned rules, per-series coverage and missingness warnings. Existing evidence snapshots are preserved.

### Evidence-backed follow-up

The operator refresh command is now `python fetch_budget_data.py --refresh`: it cleans/validates downloaded data and retrains before publishing a complete matching bundle. No separate manual training step is required. `python fetch_budget_data.py --check-only` checks data and model offline; `python train_budget_forecast.py` explicitly retrains existing local data. See the scripts' docstrings/`--help` and `budget_estimator/pipeline.py` for staging, rollback, writer locking and restart instructions. Restart/rebuild the serving app after successful refresh; startup remains offline.

See [FORECAST_IMPROVEMENT_RECORD.md](FORECAST_IMPROVEMENT_RECORD.md) for the latest schema-3 implementation, preserved before/after evidence, missing-data coverage correction, category-specific selection, benchmark comparisons, live fallbacks, and remaining work. This record supersedes the earlier schema-2 selection/evaluation description below. Current historical matched month-1/month-12 errors are 0.5421/4.9265 percentage points versus 0.5468/5.2319 for the former global Ridge. The old 29.71-point annual figure covered gasoline only and is not comparable to the new six-category average.

### Forecast review update (December 6, 2026)

The forecasting implementation now supersedes the earlier test-gated selection policy described below. Selection uses validation only; the reserved test window measures performance and never switches the winner back to the baseline. A forecast that performs poorly on that window must be reported as such, rather than hiding the result through selection.

- Compare Ridge, Random Forest, and a seasonal-repeat candidate against the trailing-trend baseline. Seasonal repeat reuses last year's monthly price changes; it does not change the national seasonally adjusted source series or predict seasonal consumption.
- Require at least 84 complete months. Evaluate month-12 endpoints at three validation origins six months apart; retain rolling next-month validation. The validation paths overlap, so their errors are not independent samples. Model selection requires improvement at both next-month and month-12 endpoints.
- Score month 12 separately from average path error. Require complete observed paths for endpoint comparisons and compare identical category coverage across candidates. Missing baseline changes are not silently averaged away.
- Save forecast origin and horizon with diagnostics. Report average path error separately, and retain rolling next-month diagnostics.
- Reweight held-out category errors by entered expenses in the active callback to show dollar error. Combine signed category errors before taking absolute total error; sum signed monthly errors before evaluating annual-total error. These are errors for a hypothetical basket with the entered weights, not observed personal spending.
- When publication lags the current input month, normalize both historical forecast and actual paths at the bridge month. Withhold month-12 and annual-total error if the available backtest does not reach those horizons. The UI explicitly identifies unavailable uncertainty and does not claim calibrated prediction intervals. The annual path currently has only one reserved forecast origin, which is inadequate for reliable interval calibration.
- Display next-month change, month-12 change, cumulative additional cost across the year, and category annual additional costs separately. Broad shelter CPI does not predict fixed mortgage principal and interest, lease renewals, or actual bills.
- Forecast artifacts use schema version 2; older artifacts require `py train_budget_forecast.py` before use.

PPI pass-through, CE defaults, regional series, and wage forecasts remain future experiments. Do not infer personal take-home wage growth from population earnings indexes. Reliable prediction intervals require additional independent calibration and coverage checks before adding them to the product.

**Status: isolated prototype implemented locally.** Work is on `feature/kitchen-table-budget-estimator`; no Cloud Run service has been deployed and no merge to `main` is authorized. This document now records both the design and the implemented prototype; the remaining team decisions are listed below.

This document turns the Kitchen Table budget-estimator idea into a reviewable specification and an isolated development plan. It focuses on the relevant rubric requirements; it does not replace the full project plan or claim that the feature alone satisfies the whole rubric.

### Current design discussion

The requester proposes three workflows: projected changes in selected expenses, occupational pay comparison, and whether pay will keep up with expenses. The redesigned flows have not yet been implemented. For the expense workflow, the requester confirmed:

- Keep the six existing CPI-mapped categories; do not add an Other expenses category for this design.
- Predict future cost changes from data rather than asking users to enter what-if assumptions.

The expense view now uses the backtested CPI method without scenario inputs. It shows category-by-category predicted amounts and changes for the next month and the 12th month, plus total changes against the entered monthly amounts. Expense totals and differences from income cover only the six selected categories; other household costs are excluded. Occupational pay comparison and the pay-growth workflow remain future work.

### Confirmed prototype boundary

- Users enter monthly take-home income and expenses for shelter/housing, broad food, electricity, gasoline, vehicle insurance, and medical care. Inputs remain in the active browser session; the app does not save budgets.
- The app supports a historical fixed-basket comparison and a backtested CPI projection. It defaults the historical CPI reference month to the latest common month.
- The 12-month outlook starts in the next calendar month. Entered expense amounts represent the current month; a CPI projection bridges the lag from the latest published CPI month and provides ratios from the current month to future months.
- The first prototype does not ask for a county, occupation, or MSA. OEWS/QCEW context remains a separate future feature.
- The page has seven charts: CPI history, historical basket comparison, waterfall contribution, monthly expense/income line, category/month heatmap, category composition area chart, and held-out forecast diagnostics.
- It runs from `budget_main.py` and uses `Dockerfile.budget` for an isolated image. Test locally first; cloud build/deployment and merge remain future, separately approved steps.
- No individual team role has been assigned. A previous `team 1` response did not identify specific human owners.

## Executive recommendation

Build a **monthly household budget planner** with:

1. User-entered monthly take-home income and monthly expenses as the primary, personal inputs.
2. A historical fixed-basket comparison using matching BLS CPI category indexes.
3. A one-month view and a 12-month roll-up. Show monthly cash flow because bills and paychecks recur monthly; use the annual view to answer savings and vacation questions.
4. A data-driven future projection. Use an ML candidate only if it beats a trailing-trend baseline at both one- and 12-month horizons; otherwise show the baseline.
5. Optional occupation and metro-area wage context from OEWS. Treat OEWS wages as gross population estimates, never as the user's take-home pay.
6. A separate QCEW comparison for the rubric's “typical county” versus “typical worker” investigation. Do not use county industry averages as the user's occupation or household income.

Develop and test this as a separate app and Cloud Run service first. Leave `main.py`, the current `Dockerfile`, the default `run.sh` deployment target, and the existing dashboard unchanged until the team approves a merge plan.

## 1. Product requirements

### User story

> As a household, I want to enter take-home income and spending, compare a selected spending basket across time, and see whether an upcoming month or year leaves money for savings or a planned expense.

### Proposed requirements and acceptance checks

| ID | Requirement | Acceptance check |
|---|---|---|
| BUD-01 | Let a user enter monthly take-home income and editable expenses by category. | Valid inputs recalculate totals; blank optional income is allowed and clearly disables surplus calculations. |
| BUD-02 | Label the month to which entered expenses apply. | The UI identifies the reference month and never implies entered amounts are actual spending history. |
| BUD-03 | Estimate a fixed basket at another historical month using CPI ratios. | For each mapped category, `estimated = entered_amount * CPI_target / CPI_reference`; inputs and output months are visible. |
| BUD-04 | Show a one-month and a 12-month view. | Monthly and cumulative differences between income and selected expenses are available; the view states its income and price assumptions. |
| BUD-05 | Show income remaining after selected expenses and an optional savings or vacation target. | The display distinguishes remaining cash from a complete household budget and shows the gap to the target. |
| BUD-06 | Future feature: provide optional occupation/geography wage context. | A selected OEWS estimate is labelled annual gross wage and shown separately from user-entered net income. Not in this prototype. |
| BUD-07 | Provide a future-cost view. | Projected category changes and the selected backtested CPI method are shown without requiring user-entered price assumptions. |
| BUD-08 | Future feature: use county QCEW data for a separate typical-county/typical-worker comparison. | County median and employment-weighted weekly wage are both shown for a selected industry and reconciled against an official BLS aggregate where possible. Not in this prototype. |
| BUD-09 | Preserve data limitations and missingness. | Missing CPI observations are not silently filled; unsupported category/geography combinations produce an explicit message. |
| BUD-10 | Keep personal budget inputs private by default. | No database, file, analytics event, or log stores income or expense values; the page explains that inputs are for the current session only. |
| BUD-11 | Work from a reproducible BLS data bundle. | A validation command can reuse a complete valid local bundle; refresh is explicit; app startup does not download data. |
| BUD-12 | Be independently testable and deployable. | Tests and a smoke test run without changing or deploying the primary `dse6000-final` Cloud Run service. |

### Recommended initial input categories

Start with categories that have a defensible CPI proxy and avoid overlapping categories:

| User category | CPI mapping | Limitation to display |
|---|---|---|
| Housing/shelter | CPI shelter | A price index, not the user's rent history, mortgage payment, or home-purchase price. |
| Food | Broad CPI food in the first iteration | Not grocery-only; consider a separately verified “food at home” series before labelling it groceries. |
| Electricity | CPI electricity | Does not represent the user's utility plan or consumption. |
| Gasoline | CPI gasoline index | Does not represent gallons purchased or the user's local pump price. |
| Vehicle insurance | CPI motor vehicle insurance | A broad index, not an individual premium quote. |
| Medical care | CPI medical care | Broad category; not a personal insurance premium or out-of-pocket forecast. |

Do not add CPI “all items” or “energy” to a budget total that already includes their component categories: those indexes overlap and would double count. They can still be displayed as context.

## 2. Interval and calculation design

### Recommendation: monthly inputs, monthly outputs, 12-month roll-up

Use **monthly** as the input and calculation interval. The implemented prototype displays:

- Selected expenses and income minus those expenses for the next calendar month.
- A month-by-month 12-calendar-month projection and the cumulative result.
- Optional annual totals, clearly derived from those monthly amounts.

Users enter pay after tax as a monthly amount. Weekly or biweekly conversion and tax estimation are not included in this prototype.

An OEWS annual median divided by 12 is only an **estimated monthly gross wage**. It is not net pay and must not replace the user's take-home input.

### Historical fixed-basket comparison

For category `c`, with user-entered amount `E_c` at an explicit reference month:

```text
historical_estimate_c =
    E_c * CPI_c(comparison_month) / CPI_c(reference_month)
```

This estimates the cost of a **fixed basket** under a broad index. It does not reconstruct the user's actual spending in the past, household inflation, or local prices.

### Future view: data-driven projection

Project CPI categories, apply those index ratios to the user's entered current-month amounts, and show forecast performance and uncertainty limitations. The user does not enter future price assumptions.

Keep the user's net income constant in the first projection unless they enter a separate income-change assumption. Do not extrapolate OEWS annual wages as a personal income forecast.

The prototype has a 12-month projection and next-calendar-month headline. Ridge Regression and Random Forest candidates use lagged CPI changes and calendar features; the baseline is the trailing 12-month CPI trend. Training, validation, and test windows are chronological. One-month errors use rolling one-step origins; 12-month errors use a held-out 12-month window. A candidate is selected only if it beats the baseline at both horizons in validation and the reserved test window. Otherwise the explicitly named baseline is used. Missing lag observations are never filled; unusable model/category forecasts are excluded from that evaluation point. Because published CPI lags the current month, the last forecast month may extend beyond the 12-month backtest horizon; the app discloses this.

On the downloaded bundle current through October 2026, Ridge beat the baseline in validation (0.56 vs. 0.62 percentage points at one month; 2.25 vs. 3.27 at 12 months), but lost in the held-out test (2.03 vs. 1.36; 3.97 vs. 3.81). Therefore the prototype selected **Trailing 12-month trend**, not Ridge or Random Forest. Re-run `python train_budget_forecast.py` after refreshing CPI data; its JSON report contains the per-horizon scores and model decision.

Forecast ranges should be calibrated from held-out errors or clearly described user-defined low/base/high scenarios. Do not label an uncalibrated range a confidence interval.

### Core cash-flow formulas

```text
projected_expense_c,m = entered_expense_c * projected_CPI_c,m / CPI_c,reference
monthly_surplus_m     = take_home_income_m - sum(projected_expense_c,m)
target_gap_m          = monthly_surplus_m - planned_savings_or_trip_amount_m
annual_surplus        = sum(monthly_surplus_m for the next 12 months)
```

Only calculate personal surplus when the user has supplied take-home income. Label totals as “selected expenses” unless the user has completed a genuinely comprehensive budget; the first release should not imply that the listed categories cover every household cost.

## 3. BLS data requirements

### Required sources

| Use | Existing or proposed file | Data needed | Purpose / boundary |
|---|---|---|---|
| Historical prices and category projection | `data/bls_budget_cpi.csv` (isolated validated bundle) | Monthly CPI-U index values from 2015 onward for all required categories. The fetch script composes the existing maps and stages only this feature's bundle. | Estimate category-specific price changes. These are national indexes, not local prices. |
| Gasoline category | `CUSR0000SETB01` in the feature-only series map | Seasonally adjusted CPI-U gasoline index; the BLS fetch succeeded and validation confirmed positive baseline and current observations through October 2026. | Use an index, not the average gasoline price per gallon; the units are not interchangeable. |
| Occupation and area wage context | `data/bls_oews_national.csv`, `data/bls_oews_msa.csv` | May 2024 OEWS detailed occupation, annual median/percentile wage, employment, and area identifiers. | Optional gross wage context by occupation and MSA/area. Not household take-home pay; occupation estimates are not available for every area. |
| County/industry comparison | `data/bls_qcew_county.csv` | Annual 2024 county-industry average employment, annual payroll, and average weekly wage. | Separate rubric analysis of typical county versus typical worker; not a person-level or occupation-level salary. |
| County-to-metro selection (later) | New crosswalk, only if approved | A maintained county-to-MSA crosswalk with vintage and FIPS as strings. | OEWS does not provide county occupational wages. This mapping must not be guessed from county names. |

The current time-series map uses seasonally adjusted U.S. city average CPI series. Keep seasonal-adjustment treatment consistent within a comparison and record it in the metadata. If the team later needs seasonal household price patterns, acquire a consistent not-seasonally-adjusted series set rather than mixing adjusted and unadjusted series silently.

The BLS CPI program publishes selected local-area indexes, not a CPI for every county. For an MVP, use national CPI for the historical basket and label it as such. A county selection can support QCEW context; it cannot make national CPI a local cost-of-living measure.

### Existing repository prior art

- [`inflation_dashboard_v7.py`](./inflation_dashboard_v7.py) contains a Kitchen Table prototype and a preliminary Budget Planner tab. Treat it as prior art to review and reuse selectively; it is not the container entrypoint. The [`Dockerfile`](./Dockerfile) starts `main:server`, while [`main.py`](./main.py) is currently the Dash example app.
- [`fetch_bls_data.py`](./fetch_bls_data.py) owns the shared BLS series map and reusable API/session helpers. It includes retries and supports the optional `BLS_API_KEY` environment variable.
- [`fetch_dashboard_data.py`](./fetch_dashboard_data.py) already builds a dashboard data bundle, validates schemas/keys/endpoints, stages outputs, records a SHA-256 receipt, and replaces output files only after validation. Prefer extending this shared path over duplicating request/parsing logic.
- [`fetch_bls_data_expanded.py`](./fetch_bls_data_expanded.py) demonstrates adding CPI series without overwriting the starter file.
- `data/bls_*.csv` is ignored by Git. The README says generated data must be present in the local build context before deployment.
- [`requirements.txt`](./requirements.txt) already includes Dash, pandas, NumPy, Plotly, scikit-learn, statsmodels, and requests. The proposed feature should not add a package until a specific need is approved.

### Fetch-on-demand and container policy

“On demand” should mean an operator runs a fetch/refresh command when preparing a data bundle, **not** that every website request or container startup calls BLS.

1. Add an explicit validation/reuse mode to the shared fetch workflow: if all required files and the manifest exist and pass validation, reuse them without network calls.
2. Provide an explicit `--refresh` option for a new BLS retrieval. Keep previous valid files untouched if retrieval or validation fails.
3. Validate content, not file existence alone: required columns and series IDs, date range and endpoints, unique series/month keys, numeric values, and supported QCEW/OEWS keys.
4. Stage outputs in a temporary directory, validate the complete bundle, then replace the existing bundle using the repository's current staging pattern. Record retrieval time, source, requested periods, series IDs, row counts, and hashes.
5. At app startup, validate/read the packaged bundle only. If required inputs are missing or invalid, stop with an actionable error naming the fetch command. Do not silently use incomplete or stale data.
6. Package validated data into the test/deployment image. Cloud Run's instance filesystem is not a durable shared cache; refreshing data should produce and deploy a new validated bundle, not depend on files written by one running instance.

Example contract (design sketch, not production code):

```python
def prepare_budget_bundle(data_dir, refresh=False):
    if not refresh and validate_complete_bundle(data_dir):
        return load_bundle(data_dir)

    staged = fetch_to_temporary_directory(data_dir)
    validate_complete_bundle(staged)
    replace_bundle_files(staged, data_dir)
    return load_bundle(data_dir)
```

`validate_complete_bundle` must report why a bundle is invalid; it must not treat a partial bundle as success. The app should call a read-only `load_bundle`, not `prepare_budget_bundle`, so an HTTP request cannot unexpectedly fetch or overwrite data.

## 4. Data cleaning and preparation

Apply and document these initial rules. Iterate with the team after inspecting the exact category coverage and user flow.

### CPI time series

1. Parse `date` as a monthly datetime; retain `series_id` and `metric` for traceability.
2. Convert `value` to numeric and report invalid/suppressed values. Do not turn missing values into zero.
3. Enforce one observation per `(series_id, date)` and one expected metric mapping per series.
4. Require valid positive values at the reference and comparison months used in a ratio.
5. Do not interpolate or forward-fill CPI gaps. The fetched bundle has missing October 2025 observations in several metrics and a missing November 2025 vehicle-insurance observation; preserve these gaps and explain unavailable category-month combinations.
6. For year-over-year changes, use `pct_change(12, fill_method=None)` or an equivalent explicit no-fill calculation.
7. Convert a category CPI change to an expense estimate only when the user selected that category and both endpoints exist.
8. Use category-specific indexes only once per entered expense; avoid adding overlapping aggregate CPI categories to the expense sum.
9. Keep an explicit metadata mapping from user label to BLS series ID, seasonal-adjustment status, geography, unit, and source URL.

### OEWS occupation data

1. Load SOC/area identifiers as strings and preserve leading zeros.
2. Filter to one analytical population: `o_group == "detailed"` and `i_group == "cross-industry"` for broad occupation-by-area comparisons.
3. Convert suppression markers and invalid wage values to missing; never interpret suppression as a zero wage.
4. Use annual columns such as `a_median`; hourly estimates are unavailable for some occupations.
5. Show annual median as gross wage. Keep annual percentile range and occupation title separate from any user-entered net income.
6. Validate unique `(area, occ_code)` rows and display when a wage estimate is suppressed or unavailable.

### QCEW county/industry data

1. Read `area_fips` and `industry_code` as strings; preserve five-digit FIPS.
2. Restrict to annual (`qtr == "A"`) 2024 observations and a consistent ownership/industry definition.
3. Exclude statewide/aggregate/unassigned FIPS (`000`/`999` endings) and non-county rows before county summaries.
4. Exclude suppressed rows and missing/non-positive employment or wage values from calculations; report excluded-row counts.
5. Compute the typical-county median from county `annual_avg_wkly_wage`.
6. Compute the typical-worker estimate as `sum(total_annual_wages) / (52 * sum(annual_avg_emplvl))`.
7. Compare county-summed results with the appropriate official QCEW `US000` summary row. Explain differences caused by suppressed county records or scope mismatches.
8. Do not call QCEW county-industry averages the selected user's profession or their household income.

### Forecast features

1. Create lag/rolling features only from information available at the forecast origin.
2. Keep train, validation, and test periods in chronological order; never randomly split months.
3. Drop training rows whose required lag features contain missing values; do not fabricate CPI observations.
4. Score models at the actual product horizons (one month and 12 months), and report errors by category as well as overall.
5. Store model name, training cutoff, feature list, data vintage, and test results with the app output or project documentation.

## 5. User flow and proposed page layout

1. **Plan my budget:** Enter monthly take-home income, reference month, category expenses, and an optional savings/vacation target.
2. **Choose context:** Optionally select an occupation and MSA to see OEWS gross-pay context. Do not require this to use the planner.
3. **Compare the past:** Choose a comparison month and see the fixed-basket estimate from national CPI.
4. **Plan ahead:** Review predicted category changes for next month and the 12th month, and the 12-month total against current spending repeated for a year.
5. **Review the result:** Show selected expenses, projected expenses, income minus selected expenses, savings target, and assumptions/coverage.
6. **Explore labor-market context:** Show the QCEW county/worker comparison separately from personal budget calculations.

### Geographic recommendation

For an initial occupation comparison, ask for **MSA/area + occupation**, not county + occupation. OEWS publishes national, state, metropolitan, and nonmetropolitan estimates; it does not provide a complete county-by-occupation wage table. If the feature later asks for county, use county for QCEW context and add a documented county-to-MSA crosswalk before showing an occupational estimate. Where local CPI does not exist, retain the national CPI label.

## 6. Visualization plan and rubric crosswalk

### Budget feature charts

| Chart | User question | Proposed type |
|---|---|---|
| CPI category history | How did the price indexes for the selected expense categories change? | Indexed multi-series line chart |
| Entered vs. estimated expenses | Which categories account for the difference between the reference basket and the comparison basket? | Grouped bar chart |
| Expense-change contributions | What is driving the total monthly change? | Waterfall chart |
| Twelve-month outlook | How do selected expenses compare with take-home income over the next year? | Monthly expense/income line chart |
| Category/month comparison | Which categories or months have the largest projected changes? | Year-by-month heatmap |
| Forecast evaluation | Did the selected CPI method predict held-out changes accurately? | Actual-vs-predicted scatter with a perfect-prediction guide |
| County vs. worker wage | Do large-employment counties shift the typical-worker wage above the typical-county median? | Dumbbell chart or county violin/box plot with weighted-average marker |
| Occupation context | How wide is the published occupation wage distribution? | OEWS 10th–90th percentile range plot |
| Wage/employment context (optional) | How do occupation pay and local employment relate? | OEWS scatter/bubble plot with employment floor |

Use titles, units, source captions, readable labels, colorblind-safe palettes, and written insights. Label projections as model estimates, not official BLS forecasts.

### Rubric alignment

| Rubric requirement | Contribution from this feature | Remaining work |
|---|---|---|
| Multiple research questions | Connect CPI changes, pay context, and household cash flow. | Team must approve the final 3–5 questions across all dashboard tabs. |
| Five documented preparation steps | CPI, QCEW, OEWS, missingness, and forecast preparation rules above. | Implement, document in the codebase, and explain them in the dashboard. |
| 10+ distinct interactive chart types | The feature provides several relevant types; the full dashboard may reuse types from other approved tabs. | Tally unique chart types after integration; repeated instances of one type do not count as distinct types. |
| Written insights | Explain fixed-basket estimates, wage definitions, geographic coverage, and budget drivers. | Add chart-specific findings based on validated outputs. |
| Two evaluated algorithms and interactive prediction | Candidate CPI forecast models can be compared using temporal holdouts; the existing POC also has a county-industry wage model. | Team must decide which model(s) satisfy the final rubric and preserve held-out evaluation when integrating. |
| QCEW typical county vs. typical worker | Separate comparison and official aggregate check described above. | Implement the calculation and benchmark comparison against matching ownership/industry definitions. |

The rubric's header states 30 points while the itemized point rows total 25. Confirm this with the instructor/team; do not assume the estimator or any unlisted item accounts for the difference.

## 7. Isolated implementation layout

Proposed feature branch: `feature/kitchen-table-budget-estimator`.

Keep the feature runnable without changing the existing main app:

```text
budget_main.py                    # standalone Dash entrypoint; exports app/server
budget_estimator/
    __init__.py
    app.py                         # standalone page, controls, charts and callbacks
    calculations.py               # CPI ratios and cash-flow calculations
    constants.py                  # category/series maps and isolated data paths
    data.py                       # bundle loading and schema checks
    forecasting.py                # candidate models and temporal evaluation
    assets/budget_estimator.css   # prototype-only styling
tests/
    test_budget_estimator.py       # data, calculations, and forecast tests
fetch_budget_data.py              # isolated fetch/reuse/refresh CLI
train_budget_forecast.py           # backtest and save data-hash-bound artifacts
Dockerfile.budget                 # isolated test image/entrypoint
```

The feature should reuse the existing dependency set and BLS helper functions. Keep the expense calculations as pure functions so they can be tested without starting Dash or contacting BLS. Do not replace `main.py` with the feature during the prototype stage.

Representative calculation interface:

```python
def estimate_fixed_basket(amount, cpi_reference, cpi_comparison):
    if amount < 0 or cpi_reference <= 0 or cpi_comparison <= 0:
        raise ValueError("Expense and CPI values must be valid and positive.")
    return amount * cpi_comparison / cpi_reference


def estimate_monthly_surplus(take_home_income, selected_expenses):
    return take_home_income - sum(selected_expenses.values())
```

Production functions should also validate finite values and category/series mappings, and return an explicit validation error rather than a plausible-looking default.

## 8. Test, deploy, and merge gates

### Local validation

1. Test data-bundle validation and no-network reuse with temporary fixture CSVs.
2. Test `estimate_fixed_basket` with equal indexes, rising/falling indexes, invalid endpoints, and missing values.
3. Test cash flow for surplus, shortfall, no optional income, savings target, and invalid/negative inputs.
4. Test that overlapping CPI categories cannot be counted twice and gasoline cannot be silently omitted from a historical calculation.
5. Test forecast preparation for chronological splits, missing CPI observations, leakage-free lags, and one-/12-month error against the baseline.
6. Run unit tests, Python syntax checks, and app smoke tests using only the feature entrypoint.
7. Before a cloud test, manually exercise historical and forecast controls in a browser and verify labels, data gaps, and small-screen layout.

The repository currently has no dedicated test directory or test-runner configuration; `run.sh` performs Python syntax validation on `main.py` and `examples/`. Use standard-library `unittest` initially or add a test dependency only after team approval. Extend the pre-deploy check to run the feature tests once the isolated feature exists.

### Google Cloud test deployment

1. Confirm the target project, billing, and permissions with the authorized project owner.
2. Build the feature image from `Dockerfile.budget` and a validated data bundle.
3. Deploy under a **new test service name**, for example `dse6000-budget-dev`, and a separate image tag.
4. Do not use the current `./run.sh` default for feature testing: it targets the existing `dse6000-final` service and `main:server`.
5. Smoke-test page load, callback updates, CPI comparisons, missing-data behavior, and server logs. Confirm no income/expense values are logged or persisted.
6. Record the image tag, data-manifest hash, test results, and deployed test URL for reviewers.
7. Do not deploy to or overwrite the existing service until a human reviewer approves the merge and release.

### Merge proposal checklist

- Requirements and open decisions approved by the team.
- Data source IDs and geography limitations verified against BLS.
- Fetch/reuse/refresh tests pass; data manifest is included with the image.
- Calculation and forecast tests pass; model performance is documented against a baseline.
- Budget inputs are not persisted or logged.
- Rubric chart-type count is checked across the integrated dashboard.
- Separate Cloud Run smoke test passes.
- A human reviewer reviews code, documentation, and test evidence before proposing a merge to `main`.

## 9. Team and AI-agent responsibilities

No repository-level `AGENTS.md`, AI-agent policy, or documented individual feature ownership was found during this design pass. The roles below are proposals, not assigned team commitments. Assign named owners at a team meeting; the prototype branch has no assigned human owner or reviewer yet.

| Role | Responsibility |
|---|---|
| Product/requirements owner | Confirm user flow, categories, reference period, horizon, privacy notice, and rubric subset. |
| BLS/data owner | Verify series IDs and definitions; own fetch, manifest, and cleaning rules. |
| Calculations/forecast owner | Own fixed-basket math, budget outputs, temporal backtest, and model comparison. |
| Dash/integration owner | Own the standalone layout, callback wiring, charts, accessibility, and isolated entrypoint. |
| QA/release reviewer | Independently check calculations, tests, rubric alignment, privacy, and separate-service deployment. |

One person may hold more than one role in a small team, but every code change should have a named human owner and reviewer.

### Suggested AI-agent use

- **Research (read-only):** Verify official BLS series/geography documentation and report citations; a human approves mappings.
- **Implementation (bounded):** Work on one isolated module at a time after the specification is approved; do not edit the production entrypoint or deploy.
- **Test/review (read-only):** Review edge cases, formulas, data leakage, and test evidence without changing the implementation under review.
- **Human responsibilities:** Decide scope, inspect generated code, run/interpret tests, protect credentials and user data, approve Cloud permissions, review the PR, and authorize deployment.

Do not send real household income, expenses, account data, API keys, or Google credentials to an AI agent. AI output is a proposal until a team member has checked it against BLS documentation and tests.

## 10. Confirmed choices and remaining decisions

The requester confirmed these prototype choices:

1. **Budget interval:** monthly inputs; show the next calendar month and a 12-month outlook.
2. **Income and expenses:** manually entered monthly net income and six selected categories: shelter/housing, food, electricity, gasoline, vehicle insurance, and medical care.
3. **Personal context:** no occupation, county, or MSA input in the prototype.
4. **Future view:** data-driven CPI method after time-based backtesting; no user-entered price scenario. Keep the baseline if ML candidates do not beat it.
5. **Persistence:** current-session inputs only; no database, saved profile, or logging of entered amounts.
6. **Charts:** five to seven relevant visualizations; prototype provides seven.
7. **Development and release:** separate feature branch/app, validate locally first, and use a separate Cloud Run service only after explicit approval.

The team still needs to decide:

1. Assign named human owners/reviewers to the roles in section 9.
2. Confirm whether broader food CPI is adequate or a food-at-home series is required.
3. Decide later whether OEWS/QCEW context belongs in this feature or elsewhere in the integrated dashboard.
4. Decide how the isolated data bundle will be staged into a future Cloud Build context. The feature image requires the validated CSV, manifest, forecast model, and report; these generated files are intentionally gitignored.
5. Confirm the target Google Cloud project, permissions, and a dedicated Cloud Run service before any deployment.
6. Decide how to extend the existing shared fetcher after the prototype proves its reuse/validation behavior; do not merge a second independent series map without review.

## 11. Proposed sequence of work

| Phase | Deliverable | Status / exit condition |
|---|---|---|
| 0. Prototype scope | Monthly inputs, six CPI categories, no geography, 5–7 charts, session-only privacy. | Confirmed by requester; named team roles remain open. |
| 1. Data audit and fetch | Separate validated CPI bundle, reuse/refresh behavior, gasoline series check. | Implemented; fetched bundle validates through October 2026. |
| 2. Calculations and tests | CPI ratios, cash flow, scenarios, data validation, forecast windows. | Implemented; focused unit tests pass. |
| 3. Standalone dashboard | Inputs, history, forecast-only expense changes, charts, explanations. | Implemented; test-client page and callback smoke checks pass. |
| 4. Forecast evaluation | Trailing-trend baseline, Ridge and Random Forest candidates, one-/12-month holdouts. | Implemented; current data selects the baseline because candidates lose on held-out data. |
| 5. Isolated Cloud Run test | Separate image and service with a documented data bundle. | Not started; requires owner approval and a safe Cloud Build data-staging decision. |
| 6. Merge proposal | PR with code, data rules, tests, screenshots/results, rubric crosswalk, and owner approvals. | Not started; requires team review before merge or production deployment. |

## 12. Sources

- BLS, [CPI series ID codes](https://www.bls.gov/cpi/factsheets/cpi-series-ids.htm) — series-ID structure and CPI series identification.
- BLS, [CPI gasoline series](https://data.bls.gov/timeseries/CUSR0000SETB01) — verify the proposed seasonally adjusted gasoline index and its current observations.
- BLS, [CPI gasoline methodology](https://www.bls.gov/cpi/factsheets/motor-fuel.htm) — gasoline index and price-measure context.
- BLS, [CPI area aggregation](https://www.bls.gov/cpi/additional-resources/cpi-area-aggregation.htm) — CPI geographic coverage and area construction.
- BLS, [Overview of BLS statistics by geography](https://www.bls.gov/bls/geography.htm) — geographic availability across BLS programs.
- BLS, [OEWS frequently asked questions](https://www.bls.gov/oes/oes_ques.htm) and [OEWS tables](https://www.bls.gov/oes/tables.htm) — occupation estimates and national/state/metro/nonmetro tables.
- BLS, [QCEW data API](https://data.bls.gov/cew/doc/toc.html) — county, industry, and aggregate employment/wage data.
- Project rubric: [`rubric.md`](./rubric.md).
- Project conventions and deployment: [`README.md`](./README.md), [`Dockerfile`](./Dockerfile), [`run.sh`](./run.sh), [`requirements.txt`](./requirements.txt).
