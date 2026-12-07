"""Offline retraining from validated local CPI; no BLS requests.

Usage: python train_budget_forecast.py [--output-dir PATH]
For new data use python fetch_budget_data.py --refresh instead. That command
cleans, validates, and trains automatically before publishing matching artifacts.
Restart/rebuild the app after success. See budget_estimator.pipeline for locking,
rollback, stale-lock recovery, and why web requests never run this workflow.
"""
import argparse
import json
from pathlib import Path

from budget_estimator.constants import DATA_DIR
from budget_estimator.pipeline import retrain_existing_bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output-dir', type=Path, default=DATA_DIR)
    args = parser.parse_args()
    report = retrain_existing_bundle(args.output_dir)
    print(f"Selected forecast method: {report['selected_model']}")
    print('Category methods: ' + json.dumps(report['selected_models_by_category'], sort_keys=True))
    print('Paired historical test errors: ' + json.dumps(report['test_mae_percentage_points_by_horizon'], sort_keys=True))
    print(f'Saved forecast artifacts under {args.output_dir.resolve()}')


if __name__ == '__main__':
    main()
