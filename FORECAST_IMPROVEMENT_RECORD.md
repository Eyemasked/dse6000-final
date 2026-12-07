# Budget forecast issues, evidence, and improvement record

Date: December 6, 2026. Scope: local six-category budget estimator; no deployment.

## Baseline evidence recorded before this round

The preceding run passed 11 calculation and regression tests and local HTTP/callback smoke checks. Those checks established software behavior, not predictive accuracy. The selected method was Ridge. Reported reserved-test category-average absolute CPI-change errors were 5.20 percentage points at one month and 29.71 at month 12; baseline errors were 5.47 and 34.37, respectively. Coverage was limited to categories with complete observations. These rounded figures are historical results, not acceptance thresholds.

`audit_budget_forecast.py` preserves the existing report once as `evidence/forecast_review_2026-12-06/before_report.json` and writes a source-hash-linked `data_audit.json` with missing months, largest observed monthly changes, and category endpoint errors. No household inputs are included.

## Issues and planned remedies

| Issue | Evidence / implication | Remedy and acceptance evidence |
|---|---|---|
| Large reserved-test errors unexplained | Aggregate error hides category failures and data problems | Audit observed/forecast changes, mappings, units, missingness, source hash, and category errors before claiming improvement |
| One method selected for all categories | Category price behavior differs | Select each category on validation only; retain baseline unless improvements hold at both endpoints |
| Weak benchmark set | No no-change or shorter-trend comparison | Add no-change, 3/6-month trends, damped trend, and a simple forecast average |
| Limited rolling evaluation | Three overlapping annual validation paths and one annual test origin | Expand rolling validation, preserve chronology and disclose coverage and overlap |
| Recursive feature forecasts | Repeated monthly prediction may accumulate error | Compare simple horizon paths first; richer features/direct horizon models require separate measured evidence |
| Historical gaps and revisions | Missing observations cannot be treated as zero inflation or truthfully reconstructed without assumptions | Preserve gaps, log exclusions, compare common category/origin coverage, do not silently fill |
| Uncertainty inadequately calibrated | One annual test path cannot support reliable interval calibration | Report historical errors and sample counts; defer intervals until independent calibration and coverage checks exist |
| CPI prices differ from bills | Fixed mortgages, consumption, renewals and personal medical needs are not modeled | Retain explicit price-only interpretation; fixed/contract expense workflows require a separate product extension |
| Test window already inspected | Reusing it to tune models would bias apparent improvement | Freeze selection rules using validation; describe rerun test results as historical comparison, require future observations for prospective confirmation |

## Execution and findings

### Live refresh and local review completed

On December 6, 2026 (America/New_York), a real BLS download, cleanup, validation, retraining, and complete-bundle publication succeeded. BLS returned unchanged values through October 2026, with source SHA-256 `a01149d1d7b0cd033d0c3581129994c50ffa8ae42d8a3a83dbdb9565b7f149cd`. The refreshed manifest retrieval time is `2026-12-07T03:33:11.157782+00:00`. Model choices and historical accuracy scores remained unchanged.

The first live attempt exposed a Windows/requests CA-store mismatch. `budget_estimator/bls_session.py` now combines OS-trusted roots with requests' bundled roots for the budget session, keeps HTTPS verification enabled, honors explicit CA environment configuration, and removes its temporary CA file after use. Linux retains the shared session behavior. No machine trust settings or installed packages were changed. Two regression tests cover explicit CA precedence and temporary verified Windows CA bundles.

The local app was started at `http://127.0.0.1:8051`. Real HTTP checks of `/`, `/_dash-layout`, and `/_dash-update-component` returned 200. The served example budget produced nine summary cards and six category predictions: shelter increased by $4.80 next month, broad food by $1.29, and medical care by $0.55; electricity and insurance visibly retain disclosed no-change fallbacks. The example uses built-in sample amounts, not household inputs. `review_local_budget.py` makes the HTTP review reproducible. Browser automation was unavailable, so this was a served-layout/callback review, not a visual screenshot inspection.

The full suite passed **21 tests** in 13.433 seconds after correcting a test fixture that initially cleared Windows SSL environment settings. Evidence is preserved separately under `evidence/live_refresh/`, including the timestamped HTTP receipt and final test result. The prior dated before/after records remain historical snapshots. The local review does not establish production forecast accuracy or authorize merging into main. No cloud image build, push, or deployment occurred; Docker and gcloud are unavailable in this local shell.

### Automated refresh follow-up

`python fetch_budget_data.py --refresh` now always runs download, coded cleanup, validation, backtesting, category selection, final fitting, live forecast-path validation, and publication of all four matching data/model artifacts. No separate manual training command is needed after a refresh. `--check-only` validates the complete data/model bundle offline without writing, downloading, or training. Cache reuse repairs a missing or incompatible model offline from valid existing CPI. `python train_budget_forecast.py` remains an explicit offline-only retraining command. Both commands accept `--output-dir PATH`; `--help` includes the execution instructions.

Shared cleanup in `budget_estimator/data.py` strips identifier/numeric whitespace, parses comma-formatted numbers, normalizes blank/dash BLS suppression markers to missing, and rejects nonnumeric, nonfinite, nonpositive, duplicate, incorrectly mapped, missing-date, or stale observations. The latest common category month must also be fresh. Missing months are reindexed in memory without imputation. Every new manifest/report records the actual missing months and cleanup policy, so future refreshes need no hardcoded October/November 2025 repair. Valid price shocks are not clipped.

`budget_estimator/pipeline.py` stages all artifacts, checks the full live forecast horizon, and publishes only after successful training/validation. A writer lock rejects overlapping refresh/retrain processes. Handled replacement failures restore previous files. Replacements are sequential, not an atomic transaction for concurrent readers; readers reject hash mismatches and the documented operator sequence is to restart/rebuild only after command success. A forcibly killed process can leave a lock; recovery instructions are in the lock function docstring. No app request or app startup triggers this pipeline.

The scripts, module/function docstrings, CLI help, generated report execution metadata, and Dockerfile contain the execution instructions. The container build uses the offline complete-bundle check. A running app caches its bundle and needs a restart or rebuilt image after successful refresh.

Verification: **19 tests passed** (including six new cleanup/refresh/rollback/locking checks); real-data offline retraining and `fetch_budget_data.py --check-only` succeeded. Network retrieval was mocked in refresh integration tests; no new BLS download or deployment was performed in this follow-up. Forecast scores remained unchanged. The preceding before/after evidence snapshots are preserved as historical records; this follow-up is captured in `refresh_pipeline_results.json`.

### Root cause and correction to the earlier interpretation

The audit found missing October 2025 observations in shelter, food, electricity, insurance, and medical care, plus missing November 2025 insurance. Gasoline has no missing observations. The previous test origin was September 2025: the evaluator required every intermediate actual observation, excluding five categories from the annual path. **The earlier 29.71-point Ridge error and 34.37-point baseline error were gasoline-only results, not representative six-category accuracy.** The earlier summary should have explicitly named that coverage. This does not mean gasoline was forecast accurately: the audit also records a 21.23% observed monthly gasoline increase in March 2026.

Endpoint errors now require an actual origin and target, not a complete intervening actual path. Annual-total errors still require every intervening month. No observations are filled or treated as zero inflation. Evaluation exclusions are saved with category, origin, model, and reason. BLS documents the underlying missing October 2025 data: https://www.bls.gov/cpi/additional-resources/2025-federal-government-shutdown-impact-cpi-faq.htm

### Implemented in this round

- Added no-change, geometric 3/6-month trends, a 6-month trend damped by 0.9 each forecast step, and an arithmetic average of no-change and geometric 3/6/12-month index paths. Candidate parameters were fixed before reading the new test comparisons; no claim that these parameters are optimal is made.
- Retained Ridge, Random Forest, seasonal repeat and the existing trailing-trend baseline as candidates/comparators.
- Select separately by category on common validation observations. A replacement must improve baseline mean absolute error by at least 5% at both month 1 and month 12, with at least three paired validation origins at each endpoint. Otherwise retain baseline. Select the eligible candidate with lowest month-12 error.
- Require nine years of complete monthly observations for expanded evaluation. Validation origins are six months apart with at least 49 history months, and validation target periods finish before test targets begin. Evaluate thirteen monthly test origins with up to twelve subsequent targets each. These rolling paths overlap and are not independent samples.
- Compare selected methods, the baseline, and the former global Ridge method on identical category/origin/horizon keys. Average errors within category, then across categories, so differing sample counts do not implicitly change category weights.
- Freeze validation choices before calculating test scores. A regression test changes the entire test-target era and confirms validation model choices remain unchanged.
- Record validation selection evidence, paired counts, per-category errors, missing-data exclusions and live fallback reasons in schema-3 artifacts. Saved model/data hashes and code hashes link the evidence to the implementation.
- At the live forecast origin, use an explicitly disclosed no-change fallback when missing recent history makes a selected model unusable. Do not silently fill data or call a different model by the selected model's name.

### Matched historical test results

Units: mean absolute cumulative CPI-change error in percentage points, with equal category weighting. Both horizons cover all six categories. Month 1 has 68 matched category/origin observations; month 12 has 67. These comparisons use the same keys across all three methods.

| Method | Month 1 | Month 12 |
|---|---:|---:|
| Existing trailing-trend baseline | 0.5868 | 6.4318 |
| Previous global Ridge, reevaluated on matched observations | 0.5468 | 5.2319 |
| Validation-selected category methods | 0.5421 | 4.9265 |

The improvement over the former global Ridge is modest, especially at month 1. Do not describe the change from the earlier gasoline-only 29.71 score to 4.93 as an accuracy improvement: the coverage and origins differ. Gasoline remains difficult (19.77-point month-12 error for the selected no-change method). Some category test results worsen: food's selected method has 0.514-point month-12 error versus 0.364 for the baseline. Test results are reported without switching winners after inspection.

| Category | Validation-selected method | Current operational method |
|---|---|---|
| Shelter | 3-month trend | 3-month trend |
| Food | 3-month trend | 3-month trend |
| Electricity | Trailing 12-month trend | No-change fallback |
| Gasoline | No price change | No price change |
| Vehicle insurance | Simple average | No-change fallback |
| Medical care | Ridge | Ridge |

Electricity and insurance fallbacks result from the documented recent-history gaps. Reported historical model comparisons evaluate validation-selected methods; they do not establish accuracy of a live fallback policy chosen because of current missingness.

### Verification and reproducibility

- `py -B audit_budget_forecast.py`: before-change snapshot and data audit captured before retraining.
- `py -B train_budget_forecast.py`: schema-3 artifacts generated successfully from the unchanged CPI bundle.
- `py -B -m unittest discover -s tests -v`: **13 tests passed**. New coverage includes missing middle months versus valid endpoints, withholding incomplete annual totals, benchmark future-data isolation, explicit missing-history failures, category selection and test-window independence.
- `py -B verify_budget_forecast.py`: both `/` and `/_dash-layout` returned HTTP 200; the real-data callback generated nine summary cards and a category table. Only built-in illustrative amounts were used.
- `git diff --check`: passed for tracked changes. Most prototype files are currently untracked; this command alone is not a complete review of their contents.

Evidence files are in `evidence/forecast_review_2026-12-06/`: `before_report.json`, `data_audit.json`, `after_report.json`, `verification.json`, and `test_results.json`. Generated deployable artifacts remain in `data/` and are ignored by Git; evidence snapshots are separate review artifacts. Nothing has been deployed, merged, or committed by this task.

### Remaining experiments and product decisions

Richer lag/trend/volatility features and direct month-12 models remain separate candidate experiments; they were not required to establish the coverage correction and benchmark comparison. Reliable prediction intervals remain deferred: the current rolling test paths overlap, have missing values, and have already been inspected. An independent calibration period, horizon-specific coverage checks, and future observations are needed before claiming prospective accuracy. The next priorities are gasoline/insurance errors, evaluation of the live fallback policy, and experiments that improve matched category errors without sacrificing coverage.

Fixed mortgage, lease renewal and variable-consumption inputs remain a product extension; the current six categories continue to represent price-driven fixed-basket estimates. PPI signals, CE demographic defaults, wage forecasts, new categories, and deployment are outside this implementation round.
