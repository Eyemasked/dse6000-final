"""Extend the starter BLS time series without overwriting any original data."""
from pathlib import Path
import pandas as pd
from fetch_bls_data import SERIES_MAP as STARTER_SERIES, fetch_bls_timeseries

# Seasonally adjusted CPI-U series, US city average.
EXTRA_SERIES = {
    'CUSR0000SAM': 'CPI_Medical_Care',
    'CUSR0000SEHF01': 'CPI_Electricity',
    'CUSR0000SETE': 'CPI_Motor_Vehicle_Insurance',
}
SERIES_MAP = {**STARTER_SERIES, **EXTRA_SERIES}


def main():
    data = Path(__file__).resolve().parent / 'data'
    original = pd.read_csv(data / 'bls_timeseries.csv')
    extra = fetch_bls_timeseries(EXTRA_SERIES, 2015, 2025)
    extra['value'] = pd.to_numeric(extra['value'], errors='coerce')
    for sid, label in EXTRA_SERIES.items():
        rows = extra.loc[extra.series_id.eq(sid)]
        valid = rows.loc[rows.value.gt(0)]
        print(label, valid.date.min(), valid.date.max(), len(valid))
        if not {'2015-12-01', '2025-12-01'}.issubset(set(pd.to_datetime(valid.date).dt.strftime('%Y-%m-%d'))):
            raise ValueError(f'{label}: missing valid comparison endpoints; no file written')
        print(f'{label}: {len(valid)} valid monthly observations')
    if set(original.series_id) & set(extra.series_id):
        raise ValueError('Extra series already exist in original data; no file written')
    combined = pd.concat([original, extra], ignore_index=True)
    if combined.duplicated(['series_id', 'date']).any():
        raise ValueError('Duplicate series/month records; no file written')
    out = data / 'bls_timeseries_expanded.csv'
    combined.sort_values(['series_id', 'date']).to_csv(out, index=False)
    print(f'Original rows: {len(original):,}; added rows: {len(extra):,}; total: {len(combined):,}')
    print(f'Saved: {out}')

if __name__ == '__main__':
    main()
