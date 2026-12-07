"""Refresh and retrain the budget estimator as one operator command.

Usage (project root, requirements.txt installed):
    python fetch_budget_data.py --refresh     # BLS -> clean -> validate -> train -> publish
    python fetch_budget_data.py --check-only  # offline check of matching data AND model
    python fetch_budget_data.py               # reuse cache; repair missing model offline

All commands accept --output-dir PATH. Optional BLS_API_KEY is read from the
environment by the shared fetcher; never put keys in code. Refresh always fits
new artifacts even if BLS returns the same values. Errors exit nonzero; only
rebuild/restart the app after success. App startup and HTTP requests never fetch
or train. A running app caches artifacts and must restart after a disk refresh.

Cleanup rules: budget_estimator.data.validate_cpi_frame. Publication, rollback,
and stale-lock recovery: budget_estimator.pipeline. No manual date-specific
repairs, imputation, or outlier clipping are required.
"""
import argparse
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from budget_estimator.constants import CPI_SERIES, DATA_DIR
from budget_estimator.bls_session import create_budget_session as create_session
from budget_estimator.data import cpi_quality_report, load_cpi_bundle, sha256_file, validate_cpi_frame
from budget_estimator.forecasting import load_forecast_bundle
from budget_estimator.pipeline import (
    bundle_writer, publish_artifacts, retrain_existing_bundle,
    validate_complete_bundle, write_forecast_artifacts,
)
from fetch_bls_data import fetch_bls_timeseries


def prepare_budget_data(data_dir=DATA_DIR, refresh=False, check_only=False):
    """Ensure matching data/model files. Stage everything before publication.

    check_only never downloads, trains, creates directories, or publishes.
    Exceptions propagate so schedulers see a nonzero exit on failure.
    """
    if refresh and check_only:
        raise ValueError('--refresh and --check-only cannot be used together.')
    data_dir = Path(data_dir).resolve()
    if check_only:
        wide = validate_complete_bundle(data_dir)
        print(f'Validated matching CPI and forecast artifacts under {data_dir}.')
        return wide
    if not refresh:
        try:
            _, wide, manifest = load_cpi_bundle(data_dir, require_recent=True)
        except (FileNotFoundError, ValueError) as exc:
            print(f'Existing CPI bundle is missing or invalid: {exc}')
        else:
            try:
                load_forecast_bundle(manifest['sha256'], data_dir=data_dir)
            except (FileNotFoundError, ValueError):
                print('Retraining from validated local CPI; no BLS download required.')
                retrain_existing_bundle(data_dir)
            print(f'Reusing matching data/model bundle through {wide.dropna().index.max():%Y-%m}.')
            return wide

    with bundle_writer(data_dir) as data_dir:
        end_year = datetime.now().year
        with create_session() as session:
            downloaded = fetch_bls_timeseries(CPI_SERIES, start_year=2015,
                                             end_year=end_year, session=session)
        clean, wide = validate_cpi_frame(downloaded, require_recent=True)
        with tempfile.TemporaryDirectory(prefix='.budget-refresh-', dir=data_dir) as staging:
            staging = Path(staging)
            csv_path = staging / 'bls_budget_cpi.csv'
            clean.to_csv(csv_path, index=False, date_format='%Y-%m-%d')
            data_hash = sha256_file(csv_path)
            quality = cpi_quality_report(wide)
            manifest = dict(retrieved_at_utc=datetime.now(timezone.utc).isoformat(),
                            start_year=2015, end_year=end_year, series=CPI_SERIES,
                            sha256=data_hash, latest_common_month=quality['latest_common_month'],
                            data_quality=quality)
            (staging / 'bls_budget_cpi_manifest.json').write_text(
                json.dumps(manifest, indent=2, allow_nan=False), encoding='utf-8')
            write_forecast_artifacts(wide, data_hash, staging)
            validate_complete_bundle(staging)
            publish_artifacts(staging, data_dir)
    print(f'Refreshed, validated, and retrained the complete budget bundle under {data_dir}.')
    return wide


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output-dir', type=Path, default=DATA_DIR)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--refresh', action='store_true', help='Download CPI and always retrain before publication.')
    mode.add_argument('--check-only', action='store_true', help='Check matching data/model offline without writes.')
    args = parser.parse_args()
    prepare_budget_data(args.output_dir, refresh=args.refresh, check_only=args.check_only)


if __name__ == '__main__':
    main()
