# Budget CPI data quality rules

`fetch_budget_data.py` downloads monthly CPI data, validates it, trains forecasts, and publishes a matching data/model bundle. These rules define what can enter that bundle. They apply to the seven configured series, including reference-only All Items CPI. Implementation: `budget_estimator/data.py`; quality rule version: 1.

## Rules and outcomes

| Rule | Implementation and outcome | Reason |
|---|---|---|
| Required structure | Reject empty input, duplicate column names, or missing `series_id`, `metric`, `date`, `value` columns. Additional columns are retained. | Avoid ambiguous or incomplete records. |
| Identifier normalization | Trim surrounding whitespace in series IDs and metric names. Require exactly the configured ID/metric pairs, including all seven series. Reject missing, unexpected, or mismatched pairs. | Prevent category substitution or partial downloads. |
| Monthly dates | Parse dates; reject unparseable or missing dates, timezones, dates outside day 1 at midnight, and months later than the current calendar month. | Maintain one unambiguous monthly time axis. Current-month observations are allowed; the rule does not assert a release-calendar date. |
| Unique observations | Reject repeated `(series_id, date)` records, even when their values agree. | Do not choose silently between duplicate source records. |
| Numeric normalization | Trim text and remove commas before numeric conversion. Blank text, nulls, and hyphen/en-dash/em-dash suppression markers remain missing. Reject other nonnumeric values and boolean values. | Preserve missingness without turning malformed values into observations. |
| Valid index levels | Reject infinity, negative infinity, zero, and negative observed values. | CPI ratios require finite positive levels. |
| Historical anchor | Every series must have a valid December 2015 observation. | Support the prototype's historical comparison anchor. |
| Freshness | With `require_recent=True`, each series and the latest complete six-category month must reach at least current month minus two months. Equality passes. | Allow publication lag while rejecting stale bundles. |
| Common category coverage | Require at least one month with all six prediction categories observed. | Establish an origin shared by the expense projections. |
| Missing months | Reindex the wide table to monthly frequency; leave absent records and suppressed observations missing. List gaps and issue report warnings. Do not interpolate, forward-fill, substitute zero, or clip shocks. | Retain source gaps and real price movements. |
| Saved data identity | On load, require the CSV SHA-256 and configured series map to match its manifest. | Detect mismatched or modified data. |
| Forecast identity | Require the model and forecast report to have the current model schema and the same data SHA-256. | Prevent forecasts trained on different data from being served. |

Freshness is enforced for refresh, normal cache reuse, offline bundle checks, and app loading. Tests and historical analysis can disable only the freshness check; future-month validation still applies. Validation failures raise errors and stop publication. A failed run does not produce a passing quality report.

## Quality evidence and forecast eligibility

After validation, `cpi_quality_report` records the policy version, baseline, publication-lag threshold, latest common category month, and per-series expected/observed/missing month counts, first/latest observations, prediction/reference role, gap dates, and warnings. It is saved in both the data manifest and newly trained forecast report. Counts span the shared wide-table date range; a series starting later has leading gaps in that range. Missingness warnings are allowed and do not establish that a model can run.

Training separately requires at least 108 complete six-category months. Learned models need 36 complete feature/target rows. Individual forecasting methods require their own recent observations; missing inputs exclude that method at an evaluation origin. If the validation-selected method cannot produce the live path, the report records a no-change fallback and its reason. See [model documentation](BUDGET_FORECAST_MODELS.md).

All four artifacts are staged and checked before publication. A writer lock prevents simultaneous refresh/training commands; handled replacement failures restore prior files. Replacements are sequential, so restart/rebuild the serving app only after a successful command. The app caches its artifacts.

## Operator commands

```powershell
py -B fetch_budget_data.py --refresh
py -B fetch_budget_data.py --check-only
```

Refresh downloads and always retrains. Check-only validates the existing bundle without downloads, training, or writes. With no option, the script reuses valid cached data/models, repairs missing or incompatible models offline, and downloads if the CPI cache is invalid. All modes accept `--output-dir PATH`.

Existing artifacts are not rewritten by this documentation change. Expanded quality evidence appears on the next refresh or offline retraining; offline retraining updates the forecast report, while refresh also updates the manifest. No rule checks geographical suitability, personal bill accuracy, or an exact BLS release schedule.
