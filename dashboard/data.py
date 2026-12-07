"""Load and prepare every dataset the dashboard uses.

This module runs once, when the dashboard starts, and exposes ready-to-plot
tables. Missing observations stay missing throughout: nothing is interpolated
or forward-filled.

Sections:
    1. Monthly national series (CPI categories, wages, JOLTS)   bls_timeseries_expanded.csv
    2. County wages by industry (Task 3)                         bls_qcew_county.csv
    3. Occupational wages                                        bls_oews_national.csv, bls_oews_msa.csv
    4. Metro Detroit comparison                                  bls_metro_detroit_comparison.csv
"""
from pathlib import Path

import pandas as pd

import qcew_weighted_wages as qcew

DATA = Path(__file__).resolve().parent.parent / 'data'

# ---------------------------------------------------------------------------
# 1. Monthly national series
# ---------------------------------------------------------------------------

# BLS metric name -> label shown on charts.
PRICE_AND_WAGE_LABELS = {
    'Avg_Hourly_Earnings_Private': 'Wages',
    'CPI_All_Items': 'Overall CPI',
    'CPI_Shelter': 'Shelter',
    'CPI_Food': 'Food',
    'CPI_Energy': 'Energy',
    'CPI_Medical_Care': 'Medical care',
    'CPI_Electricity': 'Electricity',
    'CPI_Motor_Vehicle_Insurance': 'Motor vehicle insurance',
}
JOLTS_LABELS = {
    'JOLTS_Job_Openings_k': 'Openings',
    'JOLTS_Hires_k': 'Hires',
    'JOLTS_Quits_k': 'Quits',
    'JOLTS_Layoffs_Discharges_k': 'Layoffs and discharges',
}
# The ten-year comparison window; Dec 2015 is the index baseline (= 100).
START, END = '2015-12-01', '2025-12-01'
# (label, first month, last month). Adjacent periods share their boundary month.
ECONOMIC_PERIODS = [
    ('Pre-COVID', '2015-12', '2019-12'),
    ('COVID onset', '2019-12', '2020-12'),
    ('Recovery / inflation surge', '2020-12', '2023-12'),
    ('Recent period', '2023-12', '2025-12'),
]


def _load_monthly_series():
    """Long BLS file -> (long table, wide month x metric table)."""
    long = pd.read_csv(DATA / 'bls_timeseries_expanded.csv')
    long['date'] = pd.to_datetime(long['date'], format='mixed', errors='raise')
    long['value'] = pd.to_numeric(long['value'], errors='coerce')
    long = long.sort_values(['date', 'metric'])
    assert not long.duplicated(['date', 'metric']).any(), 'Duplicate metric/month keys'
    # asfreq('MS') inserts any skipped month as an explicit NaN row.
    wide = long.pivot(index='date', columns='metric', values='value').asfreq('MS')
    return long, wide


def _period_table(series):
    """Wage growth, CPI growth and real (CPI-adjusted) wage growth within each economic period."""
    rows = []
    for label, start, end in ECONOMIC_PERIODS:
        segment = series.loc[start:end, ['Wages', 'Overall CPI']].dropna()
        change = (segment.iloc[-1] / segment.iloc[0] - 1) * 100
        real_change = ((1 + change.Wages / 100) / (1 + change['Overall CPI'] / 100) - 1) * 100
        rows.append([label, segment.index[0].strftime('%Y-%m'), segment.index[-1].strftime('%Y-%m'),
                     change.Wages, change['Overall CPI'], real_change])
    return pd.DataFrame(rows, columns=['Period', 'Start', 'End', 'Wage growth (%)', 'CPI growth (%)',
                                       'Real wage growth (%)'])


monthly_long, monthly_wide = _load_monthly_series()

# Prices and wages, every month available, with readable column names.
prices_and_wages_all = monthly_wide[list(PRICE_AND_WAGE_LABELS)].rename(columns=PRICE_AND_WAGE_LABELS)
# The same, restricted to the ten-year window.
prices_and_wages = prices_and_wages_all.loc[START:END].copy()
assert prices_and_wages.iloc[[0, -1]].notna().all().all() and (prices_and_wages.iloc[0] > 0).all()

# Every series rebased to Dec 2015 = 100, so different units share one axis.
indexed = prices_and_wages.div(prices_and_wages.iloc[0]).mul(100)
# Hourly wages in constant Dec 2015 dollars.
real_wages = (prices_and_wages.Wages * prices_and_wages['Overall CPI'].iloc[0]
              / prices_and_wages['Overall CPI'])
# Year-over-year % change. fill_method=None stops pandas from silently filling the Oct 2025 gap.
yoy = prices_and_wages_all.pct_change(12, fill_method=None).mul(100).loc[prices_and_wages.index]

# Ten-year growth (%) for each series, and real wage growth over the same span.
growth = (prices_and_wages.iloc[-1] / prices_and_wages.iloc[0] - 1) * 100
real_wage_growth = (real_wages.iloc[-1] / real_wages.iloc[0] - 1) * 100

price_comparison = growth.drop('Wages').rename('Growth (%)').rename_axis('Category').reset_index()
price_comparison['Difference vs wages (pp)'] = price_comparison['Growth (%)'] - growth.Wages
price_comparison = price_comparison.sort_values('Growth (%)')

periods = _period_table(prices_and_wages)

jolts = monthly_wide.loc[prices_and_wages.index, list(JOLTS_LABELS)].rename(columns=JOLTS_LABELS)
layoffs = jolts['Layoffs and discharges']
quits_to_layoffs = jolts.Quits.div(layoffs.where(layoffs > 0)).rename('Quits per layoff or discharge')

# ---------------------------------------------------------------------------
# 2. County wages by industry (cleaning lives in qcew_weighted_wages.py)
# ---------------------------------------------------------------------------

county_wages = qcew.load_county(DATA / 'bls_qcew_county.csv')
print('Clean rows:', len(county_wages), '| Counties:', county_wages.area_fips.nunique())
industry_gaps = qcew.summarize_industries(county_wages)   # typical county vs. typical worker
state_gaps = qcew.summarize_states(county_wages)
_benchmarks = qcew.load_benchmarks(DATA / 'bls_qcew_official_benchmarks.csv')
# Both None when the official benchmark file has not been downloaded yet.
bench_national, bench_state = (qcew.compare(county_wages, _benchmarks) if _benchmarks is not None
                               else (None, None))

industries = sorted(county_wages.industry.unique())
state_fips_options = sorted(county_wages.state_fips.unique())

# Weighted weekly wage per state, pooling the selected industries.
state_wages = (county_wages.groupby('state_fips')
               .agg(payroll=('total_annual_wages', 'sum'), employment=('annual_avg_emplvl', 'sum'))
               .reset_index())
state_wages['State'] = state_wages.state_fips.map(qcew.STATE_ABBR)
state_wages['Weekly wage'] = state_wages.payroll / (52 * state_wages.employment)

# ---------------------------------------------------------------------------
# 3. Occupational wages (OEWS)
# ---------------------------------------------------------------------------


def _detailed_occupations(frame):
    """Keep one SOC level (detailed, cross-industry) so totals are never double-counted.

    Suppressed values ('*', '#', '**') and non-positive numbers become NaN, never zero.
    """
    out = frame.loc[frame.o_group.eq('detailed') & frame.i_group.eq('cross-industry')].copy()
    for col in ['a_median', 'tot_emp', 'loc_quotient']:
        out[col] = pd.to_numeric(out[col], errors='coerce')
        out.loc[out[col] <= 0, col] = float('nan')
    return out


occupations_national = _detailed_occupations(
    pd.read_csv(DATA / 'bls_oews_national.csv', dtype={'occ_code': str}))
occupations_regional = _detailed_occupations(
    pd.read_csv(DATA / 'bls_oews_msa.csv', dtype={'occ_code': str, 'area': str}, low_memory=False))
# "San Jose-Sunnyvale-Santa Clara, CA" -> "San Jose, CA" for hover labels.
occupations_regional['metro'] = occupations_regional.area_title.str.replace(
    r'^([^-,]+)[^,]*,\s*([A-Z]{2}).*$', r'\1, \2', regex=True)
assert not occupations_national.occ_code.duplicated().any()
assert not occupations_regional.duplicated(['area', 'occ_code']).any()

# Michigan metro areas vs. the national median for the same occupation.
michigan_gaps = (occupations_regional.loc[occupations_regional.prim_state.eq('MI')]
                 .merge(occupations_national[['occ_code', 'a_median']]
                        .rename(columns={'a_median': 'national_median'}),
                        on='occ_code', validate='many_to_one')
                 .dropna(subset=['a_median', 'national_median']))
michigan_gaps['gap_pct'] = 100 * (michigan_gaps.a_median / michigan_gaps.national_median - 1)

# Occupations offered in the metro scatter: published in at least 100 metro areas.
_metro_counts = occupations_regional.dropna(subset=['a_median', 'loc_quotient', 'tot_emp']).groupby('occ_title').size()
metro_occupation_options = sorted(_metro_counts[_metro_counts >= 100].index)

# Occupations with a published median, lowest to highest; percentiles made numeric.
occupations_ranked = occupations_national.dropna(subset=['a_median']).sort_values('a_median')
for _col in ['a_pct10', 'a_pct90']:
    occupations_ranked[_col] = pd.to_numeric(occupations_ranked[_col], errors='coerce')

# The 12 occupations with the widest 10th-90th percentile pay range.
widest_pay_ranges = occupations_ranked.dropna(subset=['a_pct10', 'a_pct90']).copy()
widest_pay_ranges['spread'] = widest_pay_ranges.a_pct90 - widest_pay_ranges.a_pct10
widest_pay_ranges = widest_pay_ranges.nlargest(12, 'spread').sort_values('spread')

# ---------------------------------------------------------------------------
# 4. Metro Detroit vs. U.S. shelter prices and wages
# ---------------------------------------------------------------------------

METRO_SERIES = {
    'Detroit shelter': 'CUURS23BSAH1',
    'Detroit wages': 'SMU26198200500000003',
    'US shelter': 'CUUR0000SAH1',
    'US wages': 'CEU0500000003',
}
METRO_CSV = DATA / 'bls_metro_detroit_comparison.csv'


def load_metro_detroit():
    """Month x series table for Dec 2015-Dec 2025, or None if the file has not been fetched."""
    if not METRO_CSV.exists():
        return None
    metro = pd.read_csv(METRO_CSV)
    metro['date'] = pd.to_datetime(metro['date'], errors='raise')
    metro['value'] = pd.to_numeric(metro['value'], errors='coerce')
    if (set(zip(metro.metric, metro.series_id)) != set(METRO_SERIES.items())
            or metro.duplicated(['date', 'metric']).any()):
        raise ValueError('Unexpected Metro Detroit series or duplicate observations')
    months = pd.date_range(START, END, freq='MS', name='date')
    wide = metro.pivot(index='date', columns='metric', values='value').reindex(months)[list(METRO_SERIES)]
    wide = wide.where(wide > 0)
    if not wide.iloc[[0, -1]].notna().all().all():
        raise ValueError('Metro Detroit comparison endpoints missing')
    return wide
