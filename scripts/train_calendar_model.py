"""Run from repository root: python -m scripts.train_calendar_model.

Creates a separate candidate; never overwrites notebook artifacts.
Only observed boarding labels are used. Whole dates are split chronologically
into training, calibration and test partitions. No test labels become features.
"""

import argparse
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
import xgboost
from sklearn.compose import ColumnTransformer
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from xgboost import XGBRegressor

from backend.calendar_model import calendar_features

ROOT = Path(__file__).resolve().parents[1]


def load_boardings(path):
    frame = pd.read_csv(path, sep=';')
    required = ['Date', 'Hour', 'Station', 'Ridership']
    if frame[required].isna().any().any():
        raise ValueError('Missing observations must not be converted to zero.')
    frame['Date'] = pd.to_datetime(frame['Date'], errors='raise')
    if frame.duplicated(['Date', 'Hour', 'Station']).any():
        raise ValueError('Duplicate station-hour observations.')
    if not (frame['Hour'].between(0, 23) & (frame['Hour'] % 1 == 0)).all():
        raise ValueError('Hours must be integers from 0 to 23.')
    if not np.isfinite(frame['Ridership']).all() or (frame['Ridership'] < 0).any():
        raise ValueError('Boarding counts must be finite and nonnegative.')
    return frame.sort_values(['Date', 'Hour', 'Station']).reset_index(drop=True)


def split_dates(frame):
    dates = sorted(frame['Date'].unique())
    if len(dates) < 10:
        raise ValueError('At least 10 observed dates required.')
    first, second = int(len(dates) * .6), int(len(dates) * .8)
    return (frame[frame['Date'].isin(part)].copy()
            for part in (dates[:first], dates[first:second], dates[second:]))


def metrics(actual, predicted):
    errors = np.abs(np.asarray(actual) - predicted)
    return {
        'rmse': float(np.sqrt(mean_squared_error(actual, predicted))),
        'mae': float(mean_absolute_error(actual, predicted)),
        'r2': float(r2_score(actual, predicted)),
        'wmape_pct': float(100 * errors.sum() / np.sum(actual)) if np.sum(actual) else None,
    }


def train(data_path, output_dir):
    frame = load_boardings(data_path)
    training, calibration, test = split_dates(frame)
    known = set(training['Station'])
    if not set(frame['Station']).issubset(known):
        raise ValueError('Holdout contains unseen stations; define a cold-start policy first.')
    model = Pipeline([
        ('columns', ColumnTransformer([
            ('station', OneHotEncoder(handle_unknown='error'), ['Station']),
            ('calendar', 'passthrough', ['Hour', 'DayOfWeek', 'Is_Weekend']),
        ])),
        ('model', XGBRegressor(n_estimators=300, max_depth=6, learning_rate=.06,
                               subsample=.9, colsample_bytree=.9,
                               random_state=42, n_jobs=2)),
    ])
    model.fit(calendar_features(training), training['Ridership'])
    # Calibration is independent of fitting and final test evaluation.
    cal_pred = np.maximum(0, model.predict(calendar_features(calibration)))
    residuals = np.abs(calibration['Ridership'].to_numpy() - cal_pred)
    quantile = min(1., np.ceil((len(residuals) + 1) * .95) / len(residuals))
    radius = float(np.quantile(residuals, quantile, method='higher'))
    predictions = np.maximum(0, model.predict(calendar_features(test)))

    # A cheap seasonal baseline on the same test rows, fitted on training only.
    profile = calendar_features(training).assign(target=training['Ridership'])
    lookup = profile.groupby(['Station', 'DayOfWeek', 'Hour'])['target'].mean()
    keys = pd.MultiIndex.from_frame(calendar_features(test)[['Station', 'DayOfWeek', 'Hour']])
    baseline = lookup.reindex(keys).to_numpy()
    averages = training.groupby('Station')['Ridership'].mean().to_dict()
    baseline = np.where(np.isnan(baseline), test['Station'].map(averages), baseline)
    report = {
        'kind': 'calendar_v1',
        'data_sha256': hashlib.sha256(Path(data_path).read_bytes()).hexdigest(),
        'versions': {'sklearn': sklearn.__version__, 'xgboost': xgboost.__version__},
        'features': ['Station', 'Hour', 'DayOfWeek', 'Is_Weekend'],
        'partitions': {name: {'start': str(part['Date'].min().date()),
                               'end': str(part['Date'].max().date()), 'rows': len(part)}
                       for name, part in [('train', training), ('calibration', calibration), ('test', test)]},
        'test_metrics': metrics(test['Ridership'], predictions),
        'baseline_test_metrics': metrics(test['Ridership'], baseline),
        'interval_radius': radius,
        'test_interval_coverage': float((np.abs(test['Ridership'] - predictions) <= radius).mean()),
        'limitations': ['Only August–September 2025 observations; future drift is untested.',
                        'Time-dependent data do not guarantee nominal 95% coverage.',
                        'Boarding volume is not measured platform occupancy or train capacity.'],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump({'kind': 'calendar_v1', 'model': model, 'station_averages': averages,
                 'metadata': report}, output_dir / 'calendar_candidate.joblib')
    (output_dir / 'calendar_evaluation.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'data/station-hourly.csv')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'models/calendar_candidate')
    args = parser.parse_args()
    train(args.data, args.output_dir)
