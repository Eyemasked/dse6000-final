"""Shared operator pipeline. Never called from a web request or app startup.

Run ``python fetch_budget_data.py --refresh`` to download, clean, validate,
backtest, select, fit, and publish all four artifacts. Use ``--check-only`` for
offline validation. Run ``python train_budget_forecast.py`` to retrain from an
existing CPI bundle. Both commands support ``--output-dir PATH``.

One writer is allowed per output directory. Everything is staged and checked
before publication; a publication error restores the prior files. Publication
uses sequential file replacements, not a concurrent-reader transaction: build
or restart the app only after the operator command succeeds. App startup stays
offline and rejects mismatched hashes. No manual missing-month repairs exist.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import pickle
import json
import shutil
import tempfile

import numpy as np
import pandas as pd

from budget_estimator.constants import DATA_DIR
from budget_estimator.data import cpi_quality_report, load_cpi_bundle, sha256_file
from budget_estimator.forecasting import forecast_budget_cpi, load_forecast_bundle, train_forecast_bundle


ARTIFACT_NAMES = ("bls_budget_cpi.csv", "bls_budget_cpi_manifest.json",
                  "bls_budget_forecast.pkl", "bls_budget_forecast_report.json")


@contextmanager
def bundle_writer(data_dir):
    """Fail rather than overlap scheduled refreshes or standalone retraining.

    If a killed process leaves .budget-refresh.lock, confirm no writer is still
    running before removing that specific lock and retrying the command.
    """
    data_dir = Path(data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    lock = data_dir / ".budget-refresh.lock"
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise RuntimeError(f"Another budget writer holds {lock}; see bundle_writer docstring for stale-lock recovery.") from exc
    try:
        with os.fdopen(descriptor, "w") as target:
            target.write(f"pid={os.getpid()} started={datetime.now(timezone.utc).isoformat()}\n")
        yield data_dir
    finally:
        lock.unlink()


def write_forecast_artifacts(wide, data_hash, staged_dir):
    """Train, test the live path, and serialize before publishing any data."""
    staged_dir = Path(staged_dir)
    bundle, report = train_forecast_bundle(wide, data_hash)
    origin = pd.Timestamp(bundle["origin"])
    current = max(pd.Timestamp.today().to_period("M").to_timestamp(), origin)
    bridge = (current.to_period("M") - origin.to_period("M")).n
    prediction = forecast_budget_cpi(wide, bundle, horizon=bridge + 12)
    if not np.isfinite(prediction.to_numpy()).all() or prediction.le(0).any().any():
        raise ValueError("The trained forecast must produce a finite, positive full live path.")
    report["data_quality"] = cpi_quality_report(wide)
    report["execution"] = dict(
        trained_at_utc=datetime.now(timezone.utc).isoformat(),
        refresh_command="python fetch_budget_data.py --refresh",
        validate_command="python fetch_budget_data.py --check-only",
        offline_retrain_command="python train_budget_forecast.py",
        serving_instruction="Restart or rebuild the app after successful publication; startup never fetches or trains.",
        checked_live_horizon_months=bridge + 12,
    )
    with (staged_dir / ARTIFACT_NAMES[2]).open("wb") as target:
        pickle.dump(bundle, target)
    (staged_dir / ARTIFACT_NAMES[3]).write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    load_forecast_bundle(data_hash, data_dir=staged_dir)
    return report


def publish_artifacts(staged_dir, data_dir, names=ARTIFACT_NAMES):
    """Restore previous artifacts if any replacement fails. Caller holds lock."""
    staged_dir, data_dir = Path(staged_dir), Path(data_dir)
    with tempfile.TemporaryDirectory(prefix=".budget-backup-", dir=data_dir) as backup:
        backup = Path(backup)
        existed = {name: (data_dir / name).exists() for name in names}
        for name in names:
            if existed[name]:
                shutil.copy2(data_dir / name, backup / name)
        replaced = []
        try:
            for name in names:
                os.replace(staged_dir / name, data_dir / name)
                replaced.append(name)
        except OSError:
            for name in reversed(replaced):
                if existed[name]:
                    os.replace(backup / name, data_dir / name)
                else:
                    (data_dir / name).unlink()
            raise


def validate_complete_bundle(data_dir=DATA_DIR):
    """Offline check of matching data/model/schema; never downloads or writes."""
    _, wide, manifest = load_cpi_bundle(data_dir, require_recent=True)
    load_forecast_bundle(manifest["sha256"], data_dir=data_dir)
    return wide


def retrain_existing_bundle(data_dir=DATA_DIR):
    """Offline retraining, with the same lock, staging, and rollback as refresh."""
    with bundle_writer(data_dir) as data_dir:
        _, wide, _ = load_cpi_bundle(data_dir, require_recent=True)
        data_hash = sha256_file(data_dir / ARTIFACT_NAMES[0])
        with tempfile.TemporaryDirectory(prefix=".budget-model-", dir=data_dir) as staging:
            report = write_forecast_artifacts(wide, data_hash, staging)
            publish_artifacts(staging, data_dir, names=ARTIFACT_NAMES[2:])
    return report
