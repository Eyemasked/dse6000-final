"""Refresh integration checks: no network calls and no real personal data."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from budget_estimator.constants import CATEGORY_METRICS, CPI_SERIES
from budget_estimator.data import validate_cpi_frame
from budget_estimator.forecasting import SCHEMA_VERSION, SimpleForecast
from budget_estimator.pipeline import ARTIFACT_NAMES, bundle_writer, publish_artifacts
from fetch_budget_data import prepare_budget_data
from budget_estimator.bls_session import create_budget_session


def source_frame():
    end = pd.Timestamp.today().to_period("M").to_timestamp() - pd.DateOffset(months=1)
    months = pd.date_range("2015-12-01", end, freq="MS")
    return pd.DataFrame([dict(series_id=sid, metric=metric, date=date, value=100 + offset)
                         for sid, metric in CPI_SERIES.items()
                         for offset, date in enumerate(months)])


def fake_training(wide, data_hash):
    bundle = dict(schema_version=SCHEMA_VERSION, data_sha256=data_hash,
                  origin=str(wide.index.max().date()), selected_model="Test model",
                  selected_models_by_category={m: "No price change" for m in CATEGORY_METRICS},
                  models={m: SimpleForecast("No price change", wide[m]) for m in CATEGORY_METRICS})
    return bundle, dict(schema_version=SCHEMA_VERSION, data_sha256=data_hash)


class RefreshTests(unittest.TestCase):
    def test_explicit_ca_configuration_is_not_overridden(self):
        with patch.dict(os.environ, {"REQUESTS_CA_BUNDLE": "operator-ca.pem"}), patch(
            "budget_estimator.bls_session.create_session"
        ) as factory:
            session = factory.return_value.__enter__.return_value
            session.verify = True
            with create_budget_session() as actual:
                self.assertIs(actual, session)
                self.assertIs(actual.verify, True)

    @unittest.skipUnless(os.name == "nt", "Windows trust-store integration")
    def test_windows_ca_bundle_retains_verification_and_is_temporary(self):
        with patch.dict(os.environ, {"REQUESTS_CA_BUNDLE": "", "CURL_CA_BUNDLE": ""}), patch(
            "budget_estimator.bls_session.create_session"
        ) as factory:
            with create_budget_session() as session:
                self.assertIs(session, factory.return_value.__enter__.return_value)
                bundle = Path(session.verify)
                self.assertIn("BEGIN CERTIFICATE", bundle.read_text(encoding="ascii"))
                self.assertNotEqual(session.verify, False)
            self.assertFalse(bundle.exists())

    def test_refresh_always_trains_and_check_only_is_offline(self):
        with tempfile.TemporaryDirectory() as directory, patch(
            "fetch_budget_data.fetch_bls_timeseries", return_value=source_frame()
        ) as fetch, patch("fetch_budget_data.create_session"), patch(
            "budget_estimator.pipeline.train_forecast_bundle", side_effect=fake_training
        ) as train:
            prepare_budget_data(directory, refresh=True)
            self.assertEqual(train.call_count, 1)
            root = Path(directory)
            before = {name: (root / name).read_bytes() for name in ARTIFACT_NAMES}
            prepare_budget_data(directory, check_only=True)
            prepare_budget_data(directory)
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(train.call_count, 1)
            self.assertEqual(before, {name: (root / name).read_bytes() for name in ARTIFACT_NAMES})
            # Same incoming values still cause retraining on explicit refresh.
            prepare_budget_data(directory, refresh=True)
            self.assertEqual(train.call_count, 2)
            self.assertFalse((root / ".budget-refresh.lock").exists())

    def test_failed_training_preserves_entire_previous_bundle(self):
        with tempfile.TemporaryDirectory() as directory, patch(
            "fetch_budget_data.fetch_bls_timeseries", return_value=source_frame()
        ), patch("fetch_budget_data.create_session"), patch(
            "budget_estimator.pipeline.train_forecast_bundle", side_effect=fake_training
        ) as train:
            prepare_budget_data(directory, refresh=True)
            root = Path(directory)
            before = {name: (root / name).read_bytes() for name in ARTIFACT_NAMES}
            train.side_effect = ValueError("training failed")
            with self.assertRaisesRegex(ValueError, "training failed"):
                prepare_budget_data(directory, refresh=True)
            self.assertEqual(before, {name: (root / name).read_bytes() for name in ARTIFACT_NAMES})
            self.assertFalse((root / ".budget-refresh.lock").exists())

    def test_check_only_never_creates_output_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            absent = Path(directory) / "absent"
            with self.assertRaises(FileNotFoundError):
                prepare_budget_data(absent, check_only=True)
            self.assertFalse(absent.exists())

    def test_writer_rejects_overlap_and_cleans_lock_on_error(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "stop"):
                with bundle_writer(directory):
                    with self.assertRaisesRegex(RuntimeError, "Another budget writer"):
                        with bundle_writer(directory):
                            self.fail("Concurrent writer must not enter")
                    raise ValueError("stop")
            self.assertFalse((Path(directory) / ".budget-refresh.lock").exists())

    def test_publication_failure_rolls_back_already_replaced_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            staging = root / "staged"
            staging.mkdir()
            for name in ARTIFACT_NAMES:
                (root / name).write_bytes(b"old")
                (staging / name).write_bytes(b"new")
            original_replace = os.replace
            count = 0

            def fail_second(source, destination):
                nonlocal count
                count += 1
                if count == 2:
                    raise OSError("replacement failed")
                original_replace(source, destination)

            with patch("budget_estimator.pipeline.os.replace", side_effect=fail_second):
                with self.assertRaisesRegex(OSError, "replacement failed"):
                    publish_artifacts(staging, root)
            self.assertTrue(all((root / name).read_bytes() == b"old" for name in ARTIFACT_NAMES))

    def test_cleanup_normalizes_text_and_preserves_missing_markers(self):
        frame = source_frame()
        frame["value"] = frame["value"].astype(object)
        frame.loc[0, "value"] = " 1,234.50 "
        frame.loc[1, "value"] = " — "
        frame.loc[0, "series_id"] = " " + frame.loc[0, "series_id"] + " "
        clean, wide = validate_cpi_frame(frame)
        metric = frame.loc[0, "metric"]
        self.assertEqual(wide.loc[frame.loc[0, "date"], metric], 1234.5)
        self.assertTrue(pd.isna(wide.loc[frame.loc[1, "date"], metric]))
        self.assertEqual(len(clean), len(frame))
        for bad in (np.inf, -np.inf):
            broken = frame.copy()
            broken.loc[0, "value"] = bad
            with self.assertRaisesRegex(ValueError, "finite"):
                validate_cpi_frame(broken)


if __name__ == "__main__":
    unittest.main()
