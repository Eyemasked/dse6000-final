"""Task 5: predict a county's average weekly wage in an industry.

Two models are compared:
    * Ridge regression (linear baseline)
    * Random forest (captures non-linear effects and interactions)

Selection: 5-fold cross-validation on the training counties picks the model with the
lower average RMSE. The held-out test counties are used only afterwards, to report how
the chosen model does on places it has never seen.

Leakage guards: payroll (total_annual_wages) is excluded because weekly wage is
derived from it, and the train/test split is by county, so no county appears
on both sides.

Startup speed: cross-validation trains each model 5 extra times (~10 s on one CPU).
Its fold scores are saved to data/model_cv_cache.json, keyed by a fingerprint of the
training data, model settings, folds and scikit-learn version; any change recomputes
them. Delete the file to force a fresh run.
"""
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import sklearn

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold, GroupShuffleSplit, cross_val_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

CATEGORICAL = ['state_fips', 'industry']
NUMERIC = ['annual_avg_emplvl', 'workers_per_estab']
FEATURES = CATEGORICAL + NUMERIC
TARGET = 'annual_avg_wkly_wage'
N_FOLDS = 5
CV_CACHE = Path(__file__).resolve().parent.parent / 'data' / 'model_cv_cache.json'


def _preprocessing():
    """One-hot encode state and industry; log-transform and scale the skewed size measures."""
    numeric = Pipeline([('log', FunctionTransformer(np.log1p)), ('scale', StandardScaler())])
    return ColumnTransformer([
        ('category', OneHotEncoder(handle_unknown='ignore'), CATEGORICAL),
        ('numeric', numeric, NUMERIC),
    ])


def _candidate_models():
    return {
        'Ridge Regression': Ridge(alpha=10, solver='lsqr'),
        'Random Forest': RandomForestRegressor(n_estimators=120, min_samples_leaf=5, max_features=0.8,
                                               random_state=42, n_jobs=-1),
    }


@dataclass
class WageModels:
    fitted: dict             # model name -> fitted Pipeline
    metrics: pd.DataFrame    # CV RMSE (selection) and test MAE / RMSE / R² per model, winner first
    winner: str              # name of the best model
    test_results: pd.DataFrame  # Actual, Predicted (winner) and Industry for every test row
    n_train: int
    n_test: int

    def predict(self, state_fips, industry, employment, workers_per_estab):
        """Weekly wage the winning model predicts for one county-industry."""
        row = pd.DataFrame([[state_fips, industry, employment, workers_per_estab]], columns=FEATURES)
        return self.fitted[self.winner].predict(row)[0]


def _fingerprint(X, y, groups, name, pipeline):
    """Everything that determines a model's CV scores, hashed."""
    hasher = hashlib.sha256()
    for frame in (X, y, groups):
        hasher.update(pd.util.hash_pandas_object(frame, index=True).values.tobytes())
    # Every (nested) setting except the estimator objects themselves, whose settings are listed anyway.
    settings = sorted((key, repr(value)) for key, value in pipeline.get_params(deep=True).items()
                      if not hasattr(value, 'get_params'))
    hasher.update(repr((name, settings, N_FOLDS, sklearn.__version__)).encode())
    return hasher.hexdigest()


def _load_cv_cache():
    try:
        return json.loads(CV_CACHE.read_text())
    except (OSError, ValueError):
        return {}


def _save_cv_cache(cache):
    try:
        CV_CACHE.write_text(json.dumps(cache, indent=2))
    except OSError:
        pass   # read-only filesystem: just recompute next time


def _cross_validated_rmse(name, pipeline, X, y, groups, cache):
    """Fold RMSEs for one model, from the cache when nothing relevant has changed."""
    key = _fingerprint(X, y, groups, name, pipeline)
    if cache.get(name, {}).get('key') == key:
        return np.array(cache[name]['fold_rmse']), True
    # Folds also split by county, so a county is never in both a fold's training and validation part.
    fold_rmse = -cross_val_score(pipeline, X, y, groups=groups, cv=GroupKFold(n_splits=N_FOLDS),
                                 scoring='neg_root_mean_squared_error')
    cache[name] = {'key': key, 'fold_rmse': fold_rmse.tolist()}
    return fold_rmse, False


def train_and_compare(county_wages):
    X = county_wages[FEATURES]
    y = county_wages[TARGET]
    # Hold out 20% of counties (not rows), so the test set is truly unseen places.
    split = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    train, test = next(split.split(X, y, groups=county_wages.area_fips))
    X_train, X_test = X.iloc[train], X.iloc[test]
    y_train, y_test = y.iloc[train], y.iloc[test]
    assert not set(county_wages.area_fips.iloc[train]) & set(county_wages.area_fips.iloc[test])
    print(f'Train: {len(train):,} | Test: {len(test):,}')

    train_groups = county_wages.area_fips.iloc[train]

    cache = _load_cv_cache()
    fitted, predictions, scores, reused = {}, {}, [], []
    for name, estimator in _candidate_models().items():
        pipeline = Pipeline([('prep', _preprocessing()), ('model', estimator)])
        cv_rmse, from_cache = _cross_validated_rmse(name, pipeline, X_train, y_train, train_groups, cache)
        reused.append(from_cache)
        pipeline.fit(X_train, y_train)
        predicted = pipeline.predict(X_test)
        fitted[name], predictions[name] = pipeline, predicted
        scores.append({'Model': name,
                       'CV RMSE (training, 5-fold)': cv_rmse.mean(),
                       'CV RMSE spread (sd)': cv_rmse.std(),
                       'Test MAE': mean_absolute_error(y_test, predicted),
                       'Test RMSE': np.sqrt(mean_squared_error(y_test, predicted)),
                       'Test R²': r2_score(y_test, predicted)})
    if not all(reused):
        _save_cv_cache(cache)
    print('Cross-validation scores:', 'reused from cache' if all(reused) else 'computed and cached')
    metrics = pd.DataFrame(scores).sort_values('CV RMSE (training, 5-fold)').reset_index(drop=True)
    winner = metrics.loc[0, 'Model']
    print(f'Selected model: {winner} (lowest cross-validated RMSE on the training counties).')

    test_results = pd.DataFrame({'Actual': y_test.to_numpy(), 'Predicted': predictions[winner],
                                 'Industry': X_test.industry.to_numpy()})
    return WageModels(fitted, metrics, winner, test_results, len(train), len(test))
