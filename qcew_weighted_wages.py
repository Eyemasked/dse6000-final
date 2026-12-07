"""Task 3: "typical county" vs. "typical worker" weekly wages in QCEW 2024.

Two ways to summarize county wages for an industry:

* Unweighted county median of ``annual_avg_wkly_wage``: one vote per county,
  so a county with 10 workers counts as much as one with 100,000.
* Employment-weighted average: sum(total_annual_wages) / (52 * sum(annual_avg_emplvl)).
  ``total_annual_wages`` already scales with headcount, so big counties carry
  proportional weight. This is what the "typical worker" earns.

The weighted figure is then checked against BLS's own published U.S. (US000)
and statewide (XX000) private-sector rows from the same QCEW API files. Those
official rows include counties that BLS suppresses (disclosure_code "N") at
the county level and "statewide, county unknown" (XX999) jobs, both of which
bls_qcew_county.csv drops, so the county sum covers less employment than the
official total. ``compare`` measures that coverage gap and splits it in two.

Usage:
    python qcew_weighted_wages.py            # report; uses cached benchmarks if present
    python qcew_weighted_wages.py --refresh  # download official BLS rows first

The benchmark file (data/bls_qcew_official_benchmarks.csv) is gitignored like
the other BLS CSVs; fetch_dashboard_data.py also creates it.
"""
from __future__ import annotations

import argparse
import io
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent / 'data'
COUNTY_CSV = DATA / 'bls_qcew_county.csv'
BENCHMARK_CSV = DATA / 'bls_qcew_official_benchmarks.csv'
QCEW_URL = 'https://data.bls.gov/cew/data/api/{year}/a/industry/{code}.csv'

# 50 states + DC. QCEW's US000 total excludes Puerto Rico (72) and the Virgin Islands (78).
STATE_ABBR = dict(zip(
    '01 02 04 05 06 08 09 10 11 12 13 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 '
    '36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 54 55 56'.split(),
    'AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM '
    'NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY'.split()))
VALUE_COLS = ['annual_avg_emplvl', 'annual_avg_estabs', 'total_annual_wages', 'annual_avg_wkly_wage']


def load_county(path: Path = COUNTY_CSV, year: int = 2024) -> pd.DataFrame:
    """Private-sector county rows for the selected industries, 50 states + DC only.

    Cleaning steps (documented for the rubric):
      1. Read FIPS/codes as strings so "01001" keeps its leading zero.
      2. Drop Total_All_Industries (own_code 0) so it is never ranked beside sectors.
      3. Drop statewide/unknown pseudo-counties ending in 000 or 999.
      4. Keep 50 states + DC (drops PR 72 and VI 78) to match the US000 scope.
      5. Drop rows with missing or non-positive employment, establishments, payroll or wage.
    """
    raw = pd.read_csv(path, dtype={'area_fips': str, 'industry_code': str, 'own_code': str, 'qtr': str})
    df = raw.loc[
        raw.area_fips.str.fullmatch(r'\d{5}', na=False)
        & raw.area_fips.str[:2].isin(STATE_ABBR)
        & ~raw.area_fips.str.endswith(('000', '999'), na=False)
        & raw.year.eq(year) & raw.qtr.str.upper().eq('A')
        & raw.own_code.eq('5') & raw.industry_label.ne('Total_All_Industries')
    ].copy()
    if df.duplicated(['area_fips', 'industry_code', 'year', 'qtr', 'own_code']).any():
        raise ValueError('Duplicate county-industry keys in QCEW county file')
    for col in VALUE_COLS:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    df = df.loc[df[VALUE_COLS].gt(0).all(axis=1)].copy()
    df['state_fips'] = df.area_fips.str[:2]
    df['state'] = df.state_fips.map(STATE_ABBR)
    df['workers_per_estab'] = df.annual_avg_emplvl / df.annual_avg_estabs
    df['industry'] = df.industry_label.str.replace('_', ' ', regex=False)
    return df


def _weighted(group: pd.DataFrame) -> float:
    return group.total_annual_wages.sum() / (52 * group.annual_avg_emplvl.sum())


def summarize_industries(df: pd.DataFrame) -> pd.DataFrame:
    """Unweighted vs. weighted weekly wage per industry, with concentration measures."""
    rows = []
    for (industry, code), g in df.groupby(['industry', 'industry_code']):
        emp = g.annual_avg_emplvl.sum()
        ranked = g.sort_values('annual_avg_emplvl', ascending=False)
        top_n = max(1, round(0.05 * len(g)))
        by_state = g.groupby('state').annual_avg_emplvl.sum().sort_values(ascending=False)
        # How many of the largest counties hold half the industry's jobs?
        counties_for_half = int((ranked.annual_avg_emplvl.cumsum() < emp / 2).sum() + 1)
        rows.append({
            'industry': industry, 'industry_code': code, 'counties': len(g),
            'county_median': g.annual_avg_wkly_wage.median(),
            'county_mean': g.annual_avg_wkly_wage.mean(),
            'weighted_weekly': _weighted(g),
            'employment': emp, 'payroll': g.total_annual_wages.sum(),
            'top5pct_county_job_share': 100 * ranked.annual_avg_emplvl.iloc[:top_n].sum() / emp,
            'counties_for_half_of_jobs': counties_for_half,
            'top_state': by_state.index[0],
            'top_state_job_share': 100 * by_state.iloc[0] / emp,
            # Share of jobs in counties paying above the industry's county median.
            'jobs_above_county_median_pct': 100 * g.loc[g.annual_avg_wkly_wage > g.annual_avg_wkly_wage.median(),
                                                         'annual_avg_emplvl'].sum() / emp,
        })
    out = pd.DataFrame(rows)
    out['gap'] = out.weighted_weekly - out.county_median
    out['gap_pct'] = 100 * out.gap / out.county_median
    return out.sort_values('gap', ascending=False).reset_index(drop=True)


def summarize_states(df: pd.DataFrame) -> pd.DataFrame:
    """Per state and industry: unweighted county median vs. weighted average (for a y = x scatter)."""
    out = (df.groupby(['industry', 'state'])
             .apply(lambda g: pd.Series({
                 'counties': len(g),
                 'unweighted_median': g.annual_avg_wkly_wage.median(),
                 'weighted_avg': _weighted(g),
                 'employment': g.annual_avg_emplvl.sum()}), include_groups=False)
             .reset_index())
    out['gap'] = out.weighted_avg - out.unweighted_median
    return out


def fetch_official_benchmarks(industry_codes, year: int = 2024, session=None) -> pd.DataFrame:
    """Download BLS's published US000 and statewide private-sector rows for each industry.

    Also counts suppressed (disclosure_code "N") county rows per state, which explain why
    county sums fall short of the official totals.
    """
    import requests
    sess = session or requests.Session()
    frames = []
    try:
        for code in sorted(set(industry_codes)):
            api_code = code.replace('-', '_')
            url = QCEW_URL.format(year=year, code=api_code)
            resp = sess.get(url, timeout=60, headers={'User-Agent': 'Mozilla/5.0 (QCEW coursework)'})
            if resp.status_code != 200 or 'html' in resp.headers.get('Content-Type', '').lower():
                raise RuntimeError(f'HTTP {resp.status_code} fetching {url}')
            o = pd.read_csv(io.StringIO(resp.text), dtype={'area_fips': str, 'own_code': str, 'disclosure_code': str})
            private = o.own_code.eq('5')
            national = o.loc[private & o.agglvl_code.eq(14) & o.area_fips.eq('US000')].assign(level='national')
            state = o.loc[private & o.agglvl_code.eq(54) & o.area_fips.str[:2].isin(STATE_ABBR)].assign(level='state')
            if len(national) != 1:
                raise ValueError(f'{url}: expected exactly one US000 private row, found {len(national)}')
            county_level = o.loc[private & o.agglvl_code.eq(74) & o.area_fips.str[:2].isin(STATE_ABBR)]
            counties = county_level.loc[~county_level.area_fips.str.endswith(('000', '999'))]
            # XX999 = "statewide, county unknown": real jobs (often remote or multi-site
            # employers) that are in the state/US totals but cannot be placed in a county.
            unknown = county_level.loc[county_level.area_fips.str.endswith('999')
                                       & county_level.disclosure_code.fillna('').ne('N')]
            suppressed = counties.disclosure_code.eq('N')
            st_key = counties.area_fips.str[:2]
            per_state = pd.DataFrame({
                'suppressed_counties': suppressed.groupby(st_key).sum(),
                'published_county_rows': suppressed.groupby(st_key).size()})
            unk = unknown.groupby(unknown.area_fips.str[:2])[['annual_avg_emplvl', 'total_annual_wages']].sum()
            per_state['unknown_county_jobs'] = unk.annual_avg_emplvl
            per_state['unknown_county_payroll'] = unk.total_annual_wages
            per_state = per_state.fillna(0)
            state = state.join(per_state, on=state.area_fips.str[:2])
            national = national.assign(**per_state.sum().to_dict())
            part = pd.concat([national, state])
            part['industry_code'] = code
            part['source_url'] = url
            frames.append(part)
    finally:
        if session is None:
            sess.close()
    cols = ['industry_code', 'level', 'area_fips', 'disclosure_code', 'annual_avg_emplvl', 'total_annual_wages',
            'annual_avg_wkly_wage', 'suppressed_counties', 'published_county_rows', 'unknown_county_jobs',
            'unknown_county_payroll', 'source_url']
    out = pd.concat(frames, ignore_index=True)[cols]
    for col in ['suppressed_counties', 'published_county_rows', 'unknown_county_jobs', 'unknown_county_payroll']:
        out[col] = out[col].fillna(0).astype('int64')
    out['year'] = year
    return out


def load_benchmarks(path: Path = BENCHMARK_CSV) -> pd.DataFrame | None:
    if not path.exists():
        return None
    return pd.read_csv(path, dtype={'industry_code': str, 'area_fips': str, 'disclosure_code': str})


def _compare(local: pd.DataFrame, official: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    m = local.merge(official, on=keys, how='inner', validate='one_to_one', suffixes=('', '_official'))
    m['official_weekly'] = m.annual_avg_wkly_wage  # BLS published value
    m['difference'] = m.calculated_weekly - m.official_weekly
    m['difference_pct'] = 100 * m.difference / m.official_weekly
    m['employment_coverage_pct'] = 100 * m.employment / m.annual_avg_emplvl
    missing_emp = m.annual_avg_emplvl - m.employment
    missing_pay = m.total_annual_wages - m.payroll
    # Implied weekly wage of the jobs that are in the official total but not in our county file.
    m['excluded_jobs'] = missing_emp
    m['excluded_jobs_weekly_wage'] = (missing_pay / (52 * missing_emp)).where(missing_emp > 0)
    # Split the excluded jobs: known "county unknown" (XX999) rows vs. the rest, which is
    # mostly suppressed counties (plus any rows dropped for non-positive values).
    m['unknown_county_share_pct'] = (100 * m.unknown_county_jobs / missing_emp).where(missing_emp > 0)
    m['suppressed_other_jobs'] = missing_emp - m.unknown_county_jobs
    return m


def compare(df: pd.DataFrame, benchmarks: pd.DataFrame):
    """Return (national, state) comparison tables: county-summed weighted wage vs. official BLS."""
    bench = benchmarks.loc[benchmarks.disclosure_code.fillna('').ne('N')]
    nat_local = (df.groupby(['industry', 'industry_code'])
                   .agg(employment=('annual_avg_emplvl', 'sum'), payroll=('total_annual_wages', 'sum'),
                        counties_used=('area_fips', 'nunique')).reset_index())
    nat_local['calculated_weekly'] = nat_local.payroll / (52 * nat_local.employment)
    national = _compare(nat_local, bench.loc[bench.level.eq('national')].drop(columns=['area_fips', 'level']),
                        ['industry_code'])
    st_local = (df.groupby(['industry', 'industry_code', 'state_fips', 'state'])
                  .agg(employment=('annual_avg_emplvl', 'sum'), payroll=('total_annual_wages', 'sum'),
                       counties_used=('area_fips', 'nunique')).reset_index())
    st_local['calculated_weekly'] = st_local.payroll / (52 * st_local.employment)
    st_bench = bench.loc[bench.level.eq('state')].assign(state_fips=lambda b: b.area_fips.str[:2])
    state = _compare(st_local, st_bench.drop(columns=['area_fips', 'level']), ['industry_code', 'state_fips'])
    return national, state


def report(df: pd.DataFrame, benchmarks: pd.DataFrame | None) -> None:
    pd.set_option('display.width', 200)
    pd.set_option('display.max_columns', 20)
    s = summarize_industries(df)
    print(f'Clean county-industry rows: {len(df):,} | counties: {df.area_fips.nunique():,}\n')
    print('Typical county vs. typical worker ($/week), largest gap first:')
    print(s[['industry', 'counties', 'county_median', 'county_mean', 'weighted_weekly', 'gap', 'gap_pct',
             'top5pct_county_job_share', 'counties_for_half_of_jobs', 'top_state', 'top_state_job_share']]
          .round(1).to_string(index=False))
    if benchmarks is None:
        print(f'\nNo {BENCHMARK_CSV.name}; run with --refresh to verify against official BLS totals.')
        return
    national, state = compare(df, benchmarks)
    print('\nVerification against official BLS US000 private-sector rows:')
    print(national[['industry', 'calculated_weekly', 'official_weekly', 'difference', 'difference_pct',
                    'employment_coverage_pct', 'excluded_jobs', 'excluded_jobs_weekly_wage', 'unknown_county_jobs',
                    'suppressed_other_jobs', 'suppressed_counties']]
          .round(2).to_string(index=False))
    exact = state.difference.abs().le(1)
    print(f'\nStatewide check: {len(state):,} state-industry pairs; {exact.sum():,} within $1/week of the '
          f'official XX000 row; median |difference| ${state.difference.abs().median():.2f}.')
    worst = state.reindex(state.difference.abs().sort_values(ascending=False).index).head(8)
    print(worst[['industry', 'state', 'calculated_weekly', 'official_weekly', 'difference', 'employment_coverage_pct',
                 'unknown_county_jobs', 'suppressed_counties']].round(2).to_string(index=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--refresh', action='store_true', help='download official BLS benchmark rows first')
    args = parser.parse_args()
    df = load_county()
    if args.refresh:
        bench = fetch_official_benchmarks(df.industry_code.unique())
        bench.to_csv(BENCHMARK_CSV, index=False)
        print(f'Saved {BENCHMARK_CSV} ({len(bench):,} rows)\n')
    report(df, load_benchmarks())


if __name__ == '__main__':
    main()
