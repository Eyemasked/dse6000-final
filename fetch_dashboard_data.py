"""Rebuild the six CSV inputs for inflation_dashboard_v7.py.

Place beside the repository's existing fetch_bls_data.py and run:
    python fetch_dashboard_data.py
Requirements: pandas, requests, openpyxl (plus the existing dashboard dependencies).
Optional: set BLS_API_KEY in the environment; never put credentials in this file.

Uses the original fetcher's BLS series, QCEW industries, OEWS archive selection,
and suppression handling. New BLS downloads may differ from earlier CSVs because
of revisions. Missing months remain missing: nothing is interpolated or filled.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from fetch_bls_data import (
    QCEW_INDUSTRIES,
    SERIES_MAP,
    create_session,
    fetch_bls_timeseries,
    fetch_oews_zip,
    fetch_qcew_counties,
)
from qcew_weighted_wages import fetch_official_benchmarks

ROOT = Path(__file__).resolve().parent
EXTRA_SERIES = {
    'CUSR0000SAM': 'CPI_Medical_Care',
    'CUSR0000SEHF01': 'CPI_Electricity',
    'CUSR0000SETE': 'CPI_Motor_Vehicle_Insurance',
}
METRO_SERIES = {
    'CUURS23BSAH1': 'Detroit shelter',
    'SMU26198200500000003': 'Detroit wages',
    'CUUR0000SAH1': 'US shelter',
    'CEU0500000003': 'US wages',
}
# These national series are used by version 7's charts.
REQUIRED_METRICS = {
    'Avg_Hourly_Earnings_Private', 'CPI_All_Items', 'CPI_Shelter',
    'CPI_Food', 'CPI_Energy', 'CPI_Medical_Care', 'CPI_Electricity',
    'CPI_Motor_Vehicle_Insurance', 'JOLTS_Job_Openings_k', 'JOLTS_Hires_k',
    'JOLTS_Quits_k', 'JOLTS_Layoffs_Discharges_k',
}
PRICE_AND_WAGE_METRICS = {
    'Avg_Hourly_Earnings_Private', 'CPI_All_Items', 'CPI_Shelter',
    'CPI_Food', 'CPI_Energy', 'CPI_Medical_Care', 'CPI_Electricity',
    'CPI_Motor_Vehicle_Insurance',
}


def require_columns(frame, columns, label):
    missing = set(columns) - set(frame.columns)
    if missing:
        raise ValueError(f'{label}: missing columns {sorted(missing)}')
    if frame.empty:
        raise ValueError(f'{label}: returned no rows')


def validate_timeseries(frame, series_map, label, endpoint_metrics):
    require_columns(frame, ['series_id', 'metric', 'date', 'value'], label)
    frame = frame.copy()
    frame['date'] = pd.to_datetime(frame['date'], errors='raise')
    frame['value'] = pd.to_numeric(frame['value'], errors='coerce')
    if frame.duplicated(['date', 'metric']).any():
        raise ValueError(f'{label}: duplicate metric/month keys')
    actual = set(zip(frame['series_id'], frame['metric']))
    if actual != set(series_map.items()):
        raise ValueError(f'{label}: missing or unexpected series/metric mappings')
    if not frame['date'].dt.day.eq(1).all():
        raise ValueError(f'{label}: observations are not monthly start dates')
    for metric in series_map.values():
        rows = frame.loc[frame['metric'].eq(metric)]
        if not rows['value'].notna().any():
            raise ValueError(f'{label}: {metric} has no numeric observations')
    for metric in endpoint_metrics:
        rows = frame.loc[frame['metric'].eq(metric)].set_index('date')['value']
        for date in (pd.Timestamp('2015-12-01'), pd.Timestamp('2025-12-01')):
            if date not in rows.index or pd.isna(rows.loc[date]) or rows.loc[date] <= 0:
                raise ValueError(f'{label}: {metric} missing a positive endpoint at {date.date()}')
    return frame.sort_values(['metric', 'date']).reset_index(drop=True)


def validate_qcew(frame):
    columns = ['area_fips', 'industry_code', 'industry_label', 'own_code',
               'year', 'qtr', 'annual_avg_emplvl', 'annual_avg_estabs',
               'total_annual_wages', 'annual_avg_wkly_wage']
    require_columns(frame, columns, 'QCEW')
    frame = frame.copy()
    frame['area_fips'] = frame['area_fips'].astype(str).str.zfill(5)
    frame['industry_code'] = frame['industry_code'].astype(str)
    frame['qtr'] = frame['qtr'].astype(str).str.upper()
    if not pd.to_numeric(frame['year'], errors='coerce').eq(2024).all() or not frame['qtr'].eq('A').all():
        raise ValueError('QCEW: expected annual 2024 observations only')
    keys = ['area_fips', 'industry_code', 'year', 'qtr', 'own_code']
    if frame.duplicated(keys).any():
        raise ValueError('QCEW: duplicate county/industry/year/ownership keys')
    missing = set(QCEW_INDUSTRIES.values()) - set(frame['industry_label'])
    if missing:
        raise ValueError(f'QCEW: industries missing: {sorted(missing)}')
    return frame


def validate_oews(frame, regional):
    columns = ['occ_code', 'occ_title', 'o_group', 'i_group', 'a_median',
               'tot_emp', 'a_pct10', 'a_pct90']
    if regional:
        columns += ['area', 'prim_state']
    label = 'OEWS regional' if regional else 'OEWS national'
    require_columns(frame, columns, label)
    # Match the dashboard's analytical subset; suppressed wages remain missing.
    detail = frame.loc[frame['o_group'].eq('detailed') & frame['i_group'].eq('cross-industry')]
    if detail.empty:
        raise ValueError(f'{label}: no detailed cross-industry occupations')
    keys = ['area', 'occ_code'] if regional else ['occ_code']
    if detail.duplicated(keys).any():
        raise ValueError(f'{label}: duplicate analytical occupation keys')
    if not pd.to_numeric(detail['a_median'], errors='coerce').gt(0).any():
        raise ValueError(f'{label}: no usable annual median wages')
    if regional and not detail['prim_state'].eq('MI').any():
        raise ValueError(f'{label}: no Michigan observations for the dashboard')
    # area_type 4 = metropolitan statistical area; 6 = nonmetropolitan area (wrong workbook).
    if regional and not pd.to_numeric(frame['area_type'], errors='coerce').eq(4).all():
        raise ValueError(f'{label}: expected metropolitan areas only (area_type 4)')
    return frame


def build(output_dir):
    """Download and validate everything before replacing any dashboard CSV."""
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    all_series = {**SERIES_MAP, **EXTRA_SERIES}
    if not REQUIRED_METRICS.issubset(set(all_series.values())):
        raise ValueError('Existing fetch_bls_data.py lacks required dashboard series')
    receipt = {'retrieved_at_utc': datetime.now(timezone.utc).isoformat(),
               'timeseries_years': [2015, 2025], 'qcew_year': 2024,
               'oews_release': 'May 2024', 'files': []}
    # fetch_oews_zip picks the metropolitan (MSA_) workbook from the 'ma' archive;
    # validate_oews checks that. Metro Detroit shelter/wage series come from the API.
    with tempfile.TemporaryDirectory(prefix='.bls-staging-', dir=output_dir) as staging:
        staging = Path(staging)
        with create_session() as session:
            print('1/6 Fetching expanded national monthly series (2015-2025)...', flush=True)
            national = validate_timeseries(
                fetch_bls_timeseries(all_series, 2015, 2025, session=session),
                all_series, 'Expanded time series', PRICE_AND_WAGE_METRICS)
            national.to_csv(staging / 'bls_timeseries_expanded.csv', index=False, date_format='%Y-%m-%d')
            print('2/6 Fetching annual 2024 county employment and wages...', flush=True)
            county = validate_qcew(fetch_qcew_counties(2024, 'a', QCEW_INDUSTRIES, session=session))
            county.to_csv(staging / 'bls_qcew_county.csv', index=False)
            print('3/6 Fetching May 2024 national occupational wages...', flush=True)
            occupations = validate_oews(fetch_oews_zip('24', 'nat', session=session), regional=False)
            occupations.to_csv(staging / 'bls_oews_national.csv', index=False)
            print('4/6 Fetching May 2024 regional occupational wages...', flush=True)
            regional = validate_oews(fetch_oews_zip('24', 'ma', session=session), regional=True)
            regional.to_csv(staging / 'bls_oews_msa.csv', index=False)
            print('5/6 Fetching Metro Detroit and U.S. comparison series...', flush=True)
            metro = validate_timeseries(
                fetch_bls_timeseries(METRO_SERIES, 2015, 2025, session=session),
                METRO_SERIES, 'Metro comparison', set(METRO_SERIES.values()))
            metro.to_csv(staging / 'bls_metro_detroit_comparison.csv', index=False, date_format='%Y-%m-%d')
            print('6/6 Fetching official QCEW US000/statewide benchmarks for Task 3...', flush=True)
            sectors = county.loc[county['industry_label'].ne('Total_All_Industries'), 'industry_code'].unique()
            benchmarks = fetch_official_benchmarks(sectors, 2024, session=session)
            benchmarks.to_csv(staging / 'bls_qcew_official_benchmarks.csv', index=False)
        frames = {
            'bls_timeseries_expanded.csv': national, 'bls_qcew_county.csv': county,
            'bls_oews_national.csv': occupations, 'bls_oews_msa.csv': regional,
            'bls_metro_detroit_comparison.csv': metro,
            'bls_qcew_official_benchmarks.csv': benchmarks,
        }
        for name, frame in frames.items():
            path = staging / name
            receipt['files'].append({'name': name, 'rows': len(frame),
                                     'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        (staging / 'bls_download_receipt.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        # All downloads passed validation. Each file replacement is atomic;
        # replacing the complete set is not a multi-file transaction.
        for name in [*frames, 'bls_download_receipt.json']:
            os.replace(staging / name, output_dir / name)
        for item in receipt['files']:
            print(f"Saved {item['name']}: {item['rows']:,} rows", flush=True)
    print(f'Complete. Dashboard files are in {output_dir}')
    print('Fresh BLS revisions may differ from previously downloaded results.')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'data',
                        help='CSV destination; default is data/ beside this script')
    args = parser.parse_args()
    try:
        build(args.output_dir)
    except Exception as exc:
        parser.exit(1, f'Download failed: {exc}\nCheck connectivity, BLS availability/API limits, and the original fetcher.\n')


if __name__ == '__main__':
    main()
