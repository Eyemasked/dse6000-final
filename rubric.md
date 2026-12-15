# Final Project: U.S. Labor Market Data Story (Plotly Dash)

**Due:** Dec 15 by 11:59pm · **Points:** 30 · **Submission:** text entry box, website URL, media recording, or file upload

You've diligently refined your analytical abilities using Python throughout this course. Now, for the semester project, you'll apply what you have learned to craft a compelling interactive Data Story using the Plotly Dash framework by forming a team of at most 5 members of your choosing.

In this final project, you will use official U.S. Bureau of Labor Statistics (BLS) datasets to investigate how wages, inflation, job turnover, and geographic location interact across the American labor market. Together, these datasets provide monthly macroeconomic time series (2015–2025), county-level industry distributions (~3,140 U.S. counties plus territories), and occupational wage percentiles across ~390 Metropolitan Statistical Areas (MSAs).

> **Important:** The datasets are not included in this repository—you must download them yourself by running the starter script. By default, `fetch_bls_data.py` fetches a starter set of series and industries into `data/`, and includes commented-out options that you should uncomment or extend to pull additional sectors, geographies, or time series tailored to your team's story.

*(Optional)* If you modify `fetch_bls_data.py` to pull 20 years in a single API call instead of 10-year chunks and raise the daily rate limit from 25 to 500 queries, register for a free key at <https://data.bls.gov/registrationEngine/> and set `BLS_API_KEY` before running.

## BLS Acronyms & Glossary

- **BLS** — Bureau of Labor Statistics, the principal U.S. federal agency measuring labor market activity, working conditions, and price changes.
- **CPI / CPI-U** — Consumer Price Index (All Urban Consumers), measuring monthly inflation across consumer goods and services (overall, core, food, shelter, energy).
- **CES** — Current Employment Statistics, an employer payroll survey tracking total nonfarm jobs and average hourly earnings.
- **LAUS / CPS** — Local Area Unemployment Statistics / Current Population Survey, household-based data producing the official unemployment rate (U-3).
- **JOLTS** — Job Openings and Labor Turnover Survey, tracking monthly job openings, hires, voluntary quits, and layoffs/discharges.
- **QCEW** — Quarterly Census of Employment and Wages, near-complete county-level employment and weekly wage counts derived from Unemployment Insurance filings.
- **OEWS** — Occupational Employment and Wage Statistics, annual estimates of employment and wage percentiles (10th–90th) by occupation and region.
- **NAICS** — North American Industry Classification System, numeric codes grouping businesses by industry (e.g., 51 Information, 62 Healthcare).
- **SOC** — Standard Occupational Classification, hierarchical codes grouping workers by occupation.
- **MSA** — Metropolitan Statistical Area, a U.S. metro region (city + surrounding suburbs).
- **FIPS** — Federal Information Processing Standards code, a 5-digit state + county ID (e.g., `"01001"`).
- **Location Quotient (`loc_quotient`)** — Ratio measuring whether an occupation is more (> 1.0) or less (< 1.0) concentrated in a metro area than the U.S. average.

## Real-World Chart & Dashboard Examples Online

Explore how these exact datasets are visualized publicly for inspiration (notice that official portals mostly use line, bar, and map views—you will go deeper with distributions such as violin/ridge-style plots, dumbbells, heatmaps, and interactive Dash controls):

- **Official BLS Visuals:** BLS News Release Charts · The Economics Daily (TED) · QCEW County Map · OEWS Maps & Charts
- **Data Journalism:** USAFacts (nominal vs. real wage comparisons)
- **Interactive Series Explorers (FRED):** Hourly Earnings (CES0500000003) · CPI (CPIAUCSL) · JOLTS Openings (JTSJOL) · Unemployment (UNRATE)

---

## Project Tasks & Execution Hints

### Task 1: Acquire Data & Define Your Analytical Focus

1. **Download the starter datasets and expand your scope:**
   - Run `python fetch_bls_data.py` to generate the starter CSVs in `data/` (`bls_timeseries.csv`, `bls_qcew_county.csv`, `bls_oews_msa.csv`, `bls_oews_national.csv`).
   - Open `fetch_bls_data.py` and uncomment or add extra datasets that fit your team's topic—for example, additional NAICS industries in `QCEW_INDUSTRIES`, extra BLS series IDs in `SERIES_MAP`, or the commented-out blocks in `main()` for OEWS statewide (`st`), nonmetropolitan (`bos`), or prior-year/quarterly QCEW data.
2. **Choose one primary lens and write 3–5 research questions that connect across multiple datasets:**
   - **Industry Spotlight:** Compare sectors such as Information/Tech, Healthcare, Manufacturing, Finance, or Retail/Hospitality across `bls_qcew_county.csv` and `bls_oews_national.csv`.
     - *Hints:* Exclude total/non-county aggregates in QCEW, compare workplace scale (employment / establishments) against weekly wages, and group detailed OEWS jobs by their 2-digit SOC prefixes (e.g., `"15-"` Tech/Math, `"29-"` Healthcare, `"51-"` Production, `"41-"`/`"35-"` Retail/Food).
   - **Geographic Divide:** Compare 3–5 states or metro areas (e.g., coastal tech hubs vs. Midwest/Sun Belt, or metro vs. nonmetropolitan areas) using `bls_qcew_county.csv` and `bls_oews_msa.csv`.
     - *Hints:* Slice states in QCEW via the 2-digit State FIPS prefix of `area_fips`, inspect internal county distributions, and compare occupational concentration (`loc_quotient`) vs. pay or major job-mix shares across MSAs.
   - **Career Earnings & Inequality:** Contrast entry-level vs. high-upside occupations using `bls_oews_national.csv` (and optionally `bls_oews_msa.csv`).
     - *Hints:* Isolate detailed occupations and engineer spread metrics—such as the 90/10 ratio, dollar gap (90th − 10th), and mean-vs-median skewness—to separate flat-pay careers from top-skewed ones.
   - **Inflation vs. Paychecks:** Track real (CPI-adjusted) wage growth and labor-market tightness before, during, and after 2020 using `bls_timeseries.csv`.
     - *Hints:* Reshape long-to-wide on `date` and `metric`, index series to a shared pre-pandemic baseline (e.g., Jan 2019 = 100), deflate nominal earnings by `CPI_All_Items`, and compare Year-over-Year % changes across regimes (2015–2019, 2020, 2021–2023, 2024–2025).

### Task 2: Audit, Clean & Prepare the Datasets

`fetch_bls_data.py` already parses API dates, drops `"M13"` annual-average duplicates from monthly series, coerces OEWS `*` / `#` / `**` suppression markers to NaN, and drops QCEW `"N"` suppressed rows. Real-world gaps and quirks still remain in the downloaded CSVs—**you must audit, clean, and document at least 5 preparation steps in your codebase and Dash narrative:**

1. **Missing Values in `bls_timeseries.csv` (2025-10-01):**
   - *Hint:* Inspect missing values and read the `footnotes` column. Several CPI metrics and the unemployment rate are NaN in October 2025 due to the 2025 lapse in appropriations. Decide and justify how to handle them (e.g., avoid silent forward-filling in `.pct_change(12)` by explicitly passing `fill_method=None`, masking/dropping missing dates in real-wage or YoY calculations, and annotating the gap on charts).
2. **Suppressed & Top-Coded Wages in `bls_oews_*.csv`:**
   - *Hint:* Check `isna().sum()` across wage and employment columns. Jobs without standard 2,080-hour schedules (e.g., teachers, pilots) have NaN in hourly columns (`h_mean`, `h_median`), ultra-high-paid roles (e.g., surgeons, CEOs) hit BLS's top-coding ceiling (NaN in `a_pct90` or `a_mean`), and several thousand MSA rows lack `tot_emp` / `loc_quotient`. Use annual columns when comparing across all occupations, and explicitly handle or annotate NaNs before dumbbells, scatter plots, or ML modeling.
3. **Leading Zeros, Non-County Rows & Territories in `bls_qcew_county.csv`:**
   - *Hint:* Always load `area_fips` (and OEWS `area`) as `str` so `"01001"` doesn't become `1001`. Drop statewide/unassigned rows ending in `"000"` or `"999"` (an end-anchored regex works cleanly), and filter `area_fips[:2] <= "56"` if mapping only the 50 states + DC (excluding Puerto Rico `"72"` and Virgin Islands `"78"`). Guard against zero/non-positive values before computing ratios or log scales.
4. **SOC Hierarchy Double-Counting (`bls_oews_*.csv`):**
   - *Hint:* `o_group` mixes `"total"`, `"major"`, `"minor"`, `"broad"`, and `"detailed"` rows in the same table. Always filter to one `o_group` level per chart or summary so aggregate rows are never ranked alongside individual jobs or double counted.
5. **Small-Area Outlier Noise (`bls_oews_msa.csv` & `bls_qcew_county.csv`):**
   - *Hint:* Because `loc_quotient` is a share ratio (local job share / U.S. job share), a tiny MSA with only ~150–200 workers in a rare occupation can spike above 150–300 and squash the x-axis of a scatter plot; similarly, a small rural county with just a few establishments (e.g., one large factory or data center) can produce extreme `workers_per_estab` or weekly wage outliers that stretch violin plots. Test a minimum employment cutoff (e.g., `tot_emp >= 500` or `>= 1,000`) for MSA scatter plots and inspect/annotate upper-tail outliers in county distributions.
6. **Mixed Time-Series Units (`bls_timeseries.csv`):**
   - *Hint:* `value` mixes dollars, percentages, thousands of workers/openings, and CPI index points. Never plot raw values on one shared y-axis—instead, rescale each series's values for the time segment you are displaying (for example, normalize to Index = 100 at the start of the selected window via `100 * value / first_value_in_window` so all lines start at 100 and show % change over that segment, or apply min-max / z-score scaling), compute YoY % changes, or use faceted subplots with independent y-axes.
7. **String Cleaning, Dates & Feature Engineering:**
   - *Hint:* Convert `date` to `datetime64` and sort calendar months numerically (1..12) rather than alphabetically (Apr..Sep) in heatmaps; note that annual QCEW downloads have `qtr == "A"`. Clean display labels (`industry_label` underscores, long hyphenated MSA names like "San Jose-Sunnyvale-Santa Clara, CA", or ", All Other" suffixes via regex), and extend this further, engineer features such as `Real_Wage`, `workers_per_estab`, `quits_to_layoffs`, `spread_ratio`, `pay_skew`, or Metro Pay Premium (by joining `bls_oews_msa.csv` with `bls_oews_national.csv` on `occ_code`).

### Task 3: Required Investigation — "Typical County" vs. "Typical Worker" (Weighted vs. Unweighted)

In `bls_qcew_county.csv`, do not confuse `annual_avg_wkly_wage` (one worker's average weekly paycheck in that county) with `total_annual_wages` (the entire county's combined annual payroll, roughly `52 × annual_avg_emplvl × annual_avg_wkly_wage`).

Consider two counties in the same industry:

- **County A:** 10 workers earning $500/week → `total_annual_wages` = $260,000
- **County B:** 990 workers earning $1,500/week → `total_annual_wages` = $77,220,000
- **Unweighted county median/mean:** Gives both counties equal weight (1 vote per county) → ($500 + $1,500) / 2 = **$1,000/week** (typical county).
- **Employment-weighted average:** Adds total payrolls and divides by 52 × total employment → ($260,000 + $77,220,000) / (52 × 1,000) = **$1,490/week** (typical worker). Because `total_annual_wages` already scales by headcount, large metro counties naturally carry proportional weight.

**What you need to do:**

1. After removing `Total_All_Industries` and non-county `000`/`999` rows, compute both the **unweighted county median weekly wage** and the **employment-weighted average weekly wage** for each `industry_label`. Explain which industries exhibit the largest gap and what that reveals about geographic concentration.
   - *Visualization Hint:* Show the county distribution alongside the weighted metric—for example, a violin/box plot with an overlaid weighted-average marker, a dumbbell chart, a grouped bar chart, or a 50-state scatter of `unweighted_median` vs. `weighted_avg` against a y = x reference line.
2. **Verify against official BLS totals outside your calculations:** Compare your county-summed weighted averages against published national or state figures from any of these official sources:
   - **Raw QCEW CSV summary rows:** The same BLS endpoints used by `fetch_bls_data.py` (e.g., <https://data.bls.gov/cew/data/api/2024/a/industry/51.csv>) include pre-computed `US000` (`agglvl_code == 14`, `own_code == 5` for private sectors; `10`/`0` for Total) and statewide `"XX000"` (`agglvl_code == 54` or `50`) rows.
   - **BLS QCEW Data Viewer:** Interactive tables for U.S., state, and county private-sector wages.
   - **BLS QCEW State & County Map:** Interactive map showing national, state, and county weekly wages side by side.
   - *Hint:* If your county sum differs slightly from `US000`, think about why—small counties with suppressed values (`disclosure_code == "N"`) are excluded from `bls_qcew_county.csv` but included in the national `US000` aggregate. Documenting that discrepancy is a great data-literacy check!

### Task 4: Build an Interactive Plotly Dash Story (10+ Distinct Chart Types)

Your Dash app must include **at least 10 distinct chart types** connected to interactive Dash controls (dropdowns, sliders, tabs, or cross-filtering) and accompanied by clear titles, subtitles, axis labels with units, zero overlapping text, source captions (*Source: U.S. Bureau of Labor Statistics*), and written insights explaining what each visualization reveals.

Use the following 10 chart prompts & hints as your core blueprint (feel free to adapt them to your chosen Task 1 lens):

1. **Indexed / Multi-Series Line Chart** (`bls_timeseries.csv`)
   - *Question:* Are private-sector wages keeping pace with inflation across categories (Shelter, Food, Energy)?
   - *Hint:* Re-index each series to 100 in a shared baseline month (e.g., 2019-01-01) before plotting on a common y-axis.
2. **Bar / Grouped Bar Chart** (`bls_oews_national.csv` or `bls_timeseries.csv`)
   - *Question:* Which occupations pay the highest/lowest median wages, or how do annual JOLTS Hires, Quits, and Layoffs compare over time?
   - *Hint:* Horizontal bars work best for long occupation titles; grouped bars work well for annual JOLTS turnover comparisons.
3. **Violin Plot with Box / Quartile Overlay** (`bls_qcew_county.csv` or `bls_oews_msa.csv`)
   - *Question:* How unequal are county-level weekly wages within each industry, or occupational medians?
   - *Hint:* Combine a violin density with an embedded box plot and outlier points to expose bimodal or heavy-tailed distributions that averages hide.
4. **Range Plot** (`bls_oews_national.csv`)
   - *Question:* Which occupations have the widest gap between entry-level (`a_pct10`) and senior-level (`a_pct90`) annual pay?
5. **Scatter / Bubble Plot** (`bls_oews_msa.csv`)
   - *Question:* Does regional job concentration (`loc_quotient`) correlate with higher median pay (`a_median`) across metro areas?
   - *Hint:* Filter to 1–2 occupations, size bubbles by `tot_emp`, apply an employment floor to avoid tiny-MSA noise, and include clean city hover labels.
6. **Calendar Heatmap** (`bls_timeseries.csv`)
   - *Question:* How do seasonality and macroeconomic shocks appear across months and years?
   - *Hint:* Pivot `Unemployment_Rate_Pct` (or MoM CPI % change) into a year × month grid ordered numerically 1..12 and annotate or highlight the missing 2025-10 cell.
7. **Choropleth Map** (`bls_qcew_county.csv`)
   - *Question:* Where are high- and low-wage counties clustered geographically for a given industry?
   - *Hint:* Pass 5-digit string `area_fips` to a U.S. counties GeoJSON choropleth, filter to one `industry_label` (or drive it via a Dash dropdown), and exclude non-state territories if focusing on the 50 states + DC.
8. **Histogram with Marginal Density / Ridge-Style View** (`bls_qcew_county.csv`)
   - *Question:* How do wage distributions compare across sectors or selected states (CA, TX, NY, OH)?
   - *Hint:* Pair histograms with violin/box plots etc.
9. **Small Multiples (Faceted Line Chart) or Slopegraph** (`bls_timeseries.csv`)
   - *Question:* How did JOLTS Openings, Hires, Quits, and Layoffs evolve around 2020–2025, or how much did CPI categories shift between two benchmark years?
   - *Hint:* For faceted small multiples across mixed-scale series, unlock independent y-axes (`matches=None`); for slopegraphs, aggregate to annual means for two years (e.g., 2019 vs. 2024).
10. **Your own chart** that shows some meaningful insight.

#### Extra NAICS Sectors You Can Uncomment in `fetch_bls_data.py`

Beyond the 4 starter sectors in `QCEW_INDUSTRIES`, `fetch_bls_data.py` includes commented-out 2-digit NAICS sectors ready to uncomment (note that BLS uses underscores for ranges like `48_49`):

| NAICS Code | Industry | Analytical & Visual Hook |
|---|---|---|
| 31_33 | Manufacturing | Broadly distributed industrial employment; pairs well with Construction (23) and Retail (44_45). |
| 72 | Accommodation & Food Services | Low median wages with resort/urban outliers—strong contrast against Tech (51). |
| 52 | Finance & Insurance | Even sharper hub concentration than Tech (NYC, Charlotte, Chicago)—extreme upper-tail violin and weighted-vs-unweighted gap. |
| 54 | Professional, Scientific & Technical Services | Pairs with 51 (Tech) and 52 (Finance) for a "Knowledge Economy Trio." |
| 21 | Mining, Quarrying & Oil/Gas Extraction | Flips the urban-vs-rural pattern: peak wages appear in rural energy counties (West Texas, North Dakota, Wyoming). |
| 23 | Construction | Broadly present across nearly all counties; pairs naturally with 31_33 (Manufacturing). |
| 48_49 | Transportation & Warehousing | Highlights regional logistics/fulfillment hubs vs. 44_45 (Retail Trade). |
| 61 | Educational Services (Private) | Contrasts college-town/institutional counties against 62 (Healthcare). |
| 71 | Arts, Entertainment & Recreation | Exposes tourism/resort outlier counties on violin + strip plots. |

**Suggested 4-Sector Bundles:** White-Collar Hubs (51, 52, 54, 62) · Goods, Logistics & Retail (23, 31_33, 48_49, 44_45) · Urban vs. Rural Wealth Engines (51, 52, 21, 31_33) · Experience & Care Economy (61, 62, 71, 72).

### Task 5: Predictive Modeling & Interactive Prediction Interface (Model Building)

By this stage, you understand the structure and edge cases of the BLS datasets. Build a predictive modeling workflow and integrate it directly into your Dash app:

1. **Frame a Well-Posed Prediction Problem (Regression or Classification):**
   - *Regression ideas:* Predict a county's weekly wage (`bls_qcew_county.csv`) from workplace size (`workers_per_estab`), county employment scale, industry sector, and state; or predict an occupation's metro median salary / Metro Pay Premium (`bls_oews_msa.csv` + `bls_oews_national.csv`) from `loc_quotient`, local employment, SOC family, and primary state.
   - *Classification ideas:* Predict whether a county pays above its within-industry median (`bls_qcew_county.csv`), or whether an MSA beats the national median wage (`bls_oews_msa.csv` + `bls_oews_national.csv`).
   - *Pitfall Hint:* Watch out for target leakage (for example, do not predict `a_pct90 / a_pct10 > 2.5` using `a_pct10` as an input feature) and make sure you filter to one `o_group` level and remove summary rows (`Total_All_Industries`, `000`/`999`) and NaNs before modeling.
2. **Compare at Least 2 Different ML Algorithms:**
   - *Hint:* Perform a proper train/test split (stratified for classification) and use a clean preprocessing pipeline (e.g., encoding categoricals like industry/state/SOC group and scaling numeric features where appropriate).
   - Evaluate at least 2 distinct algorithms—for instance, Linear/Ridge Regression vs. Random Forest or Gradient Boosting Regressor (regression), or Logistic Regression vs. Random Forest / Gradient Boosting Classifier (classification).
   - Compare models on held-out test metrics (RMSE, MAE, R² for regression; Accuracy, F1, ROC-AUC, and confusion matrix for classification) and document why you selected the winning model.
3. **Build an Interactive Prediction UI in Plotly Dash:**
   - *Hint:* Add a dedicated Dash tab or section with user input controls (`dcc.Dropdown`, `dcc.Input`, or `dcc.Slider` for your model's features) and a callback that runs the winning trained model to display the predicted value (and class probability or comparison to the actual industry/national benchmark).

---

## Deliverables & Grading Rubric

Submit a zip file of your project and the URL of your group presentation video, and the URL of your deployed Plotly Dash application, containing:

| Component | Points | Criteria |
|---|---|---|
| Introduction & Research Questions | 3 | Cohesive focus lens, context, and clear multi-dataset questions |
| Data Cleaning & Preparation | 5 | At least 5 documented steps covering missing values (including 2025-10-01 time-series gaps and OEWS suppression), `o_group`/FIPS filtering, and reshaping/feature engineering |
| Visualizations (10+ distinct chart types) | 10 | Interactive Dash charts with appropriate encodings, legible labels, zero overlapping text, and colorblind-safe palettes |
| Written Insights & Narrative | 2 | Clear interpretation of what each chart reveals (e.g., why violin plots and weighted-vs-unweighted checks expose concentration that averages hide) |
| Model Building | 5 | Train/test evaluation of at least 2 different ML algorithms, justified selection of the best model, and an interactive Dash interface where users can input values for live prediction |
| **Video** | −2 if missing | Max 15 minutes, explaining the code and the workings of the project; **all team members must explain their part to receive credit**. Share the video URL on Canvas. |

*Tip:* The easiest way to create the video may be to start a Microsoft Teams meeting and record it while each team member takes a turn explaining.

---

## Reference: Engineered Features

| # | Feature | Dataset(s) | Formula | What It Measures |
|---|---|---|---|---|
| 1 | `Real_Wage` | `bls_timeseries.csv` (pivoted wide) | `Avg_Hourly_Earnings_Private * (CPI_base / CPI_month)` | Inflation-adjusted purchasing power of hourly pay in constant dollars of your chosen reference month (`CPI_base`). |
| 2 | `quits_to_layoffs` | `bls_timeseries.csv` (pivoted wide) | `JOLTS_Quits_k / JOLTS_Layoffs_Discharges_k` | Worker bargaining power / labor tightness—values well above 1 mean workers are voluntarily quitting faster than they are being laid off. |
| 3 | `workers_per_estab` | `bls_qcew_county.csv` | `annual_avg_emplvl / annual_avg_estabs` | Average workplace size (employees per business location) in a county and industry. |
| 4 | `spread_ratio` | `bls_oews_national.csv` (or MSA) | `a_pct90 / a_pct10` | Career earnings upside—how many times more the top 10% earn than the bottom 10% in the same occupation. |
| 5 | `pay_skew` | `bls_oews_national.csv` (or MSA) | `(a_mean - a_median) / a_median` | Top-heaviness of pay—how far high-end earners pull the average (`a_mean`) above the typical worker (`a_median`). |
| 6 | Metro Pay Premium (%) | `bls_oews_msa.csv` + `bls_oews_national.csv` (joined on `occ_code`) | `100 * (a_median_msa - a_median_nat) / a_median_nat` | Percentage premium (or discount) a metro area pays for the same occupation compared to the U.S. national median. |
