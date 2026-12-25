"""Regression checks for serving and leakage-free training contracts."""

import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backend.predictor import MetroPredictor
from backend.calendar_model import calendar_features
from backend.schemas import ForecastRequest, SinglePredictionRequest
from scripts.train_calendar_model import load_boardings, split_dates


class RecordingModel:
    def __init__(self):
        self.frames = []

    def predict(self, frame):
        self.frames.append(frame.copy())
        return np.array([100.])


@pytest.fixture
def predictor():
    predictor = MetroPredictor.__new__(MetroPredictor)
    predictor.model = RecordingModel()
    predictor.station_avg_map = {'Test Station': 100.}
    predictor.mode = 'legacy_heuristic'
    predictor.metadata = {}
    return predictor


def test_single_rolling_window_matches_training(predictor):
    predictor.predict_single('Test Station', '2025-09-25', 7,
                             lag_1h=10, lag_2h=20, lag_3h=30, lag_24h=999)
    row = predictor.model.frames[0].iloc[0]
    assert row.Rolling_3h == 20
    assert row.Rolling_3h_Std == 10  # pandas training uses sample std, ddof=1
    assert row.Is_Morning_Peak == 1


def test_forecast_seeds_refer_to_previous_hours(predictor):
    result = predictor.predict_24h_forecast('Test Station', '2025-09-25',
        seed_9pm_prev=10, seed_10pm_prev=20, seed_11pm_prev=30)
    midnight = predictor.model.frames[0].iloc[0]
    one_am = predictor.model.frames[1].iloc[0]
    assert midnight.Lag_1h == 30
    assert midnight.Lag_2h == 20
    assert midnight.Rolling_3h == 20
    assert one_am.Lag_1h == result['hourly_forecast'][0]['predicted_boarding']
    assert one_am.Rolling_3h == pytest.approx((20 + 30 + 100) / 3)
    assert result['total_daily_predicted'] == sum(p['predicted_boarding'] for p in result['hourly_forecast'])


def test_observed_midnight_is_not_previous_day_seed(predictor):
    result = predictor.predict_24h_forecast('Test Station', '2025-09-25', seed_midnight=321)
    assert result['hourly_forecast'][0]['predicted_boarding'] == 321
    assert predictor.model.frames[1].iloc[0].Lag_1h == 321


@pytest.mark.parametrize('hour', [True, '9', 9.5])
def test_hour_validation_is_strict(hour):
    with pytest.raises(ValueError):
        SinglePredictionRequest(station='Test', date='2025-09-25', hour=hour)


@pytest.mark.parametrize('seed', ['seed_11pm_prev', 'seed_10pm_prev', 'seed_9pm_prev'])
def test_null_previous_day_seeds_rejected(seed):
    with pytest.raises(ValueError):
        ForecastRequest(station='Test', date='2025-09-25', **{seed: None})


def test_prediction_range_is_not_claimed_as_calibrated(predictor):
    result = predictor.predict_single('Test Station', '2025-09-25', 9)
    assert result['confidence_interval']['confidence_level'] == 'uncalibrated'


def test_calendar_features_never_consume_labels_or_exits():
    frame = pd.DataFrame({'Station': ['A'], 'Date': ['2025-09-25'], 'Hour': [9],
                          'Ridership': [10], 'Boarding_Count': [10], 'Exit_Count': [10]})
    before = calendar_features(frame)
    frame[['Ridership', 'Boarding_Count', 'Exit_Count']] = 99999
    pd.testing.assert_frame_equal(before, calendar_features(frame))


def test_date_splits_are_disjoint_and_ordered():
    frame = pd.DataFrame({'Date': pd.date_range('2025-01-01', periods=20).repeat(2)})
    train, calibration, test = split_dates(frame)
    assert train.Date.max() < calibration.Date.min() < test.Date.min()
    assert calibration.Date.max() < test.Date.min()
    assert len(train) + len(calibration) + len(test) == len(frame)


def test_missing_labels_not_synthesized(tmp_path):
    path = tmp_path / 'raw.csv'
    path.write_text('Date;Hour;Station;Ridership\n2025-01-01;0;A;\n')
    with pytest.raises(ValueError, match='Missing observations'):
        load_boardings(path)


def test_duplicate_observations_rejected(tmp_path):
    path = tmp_path / 'raw.csv'
    path.write_text('Date;Hour;Station;Ridership\n2025-01-01;0;A;1\n2025-01-01;0;A;2\n')
    with pytest.raises(ValueError, match='Duplicate'):
        load_boardings(path)


def test_import_has_no_artifact_loading(tmp_path):
    root = Path(__file__).resolve().parents[1]
    code = (
        f'import sys; sys.path.insert(0, {str(root)!r}); '
        'import joblib; '
        'joblib.load = lambda *a, **k: (_ for _ in ()).throw(AssertionError("import loaded model")); '
        'import backend.main'
    )
    subprocess.run([sys.executable, '-c', code], cwd=tmp_path, check=True, timeout=30)


def test_missing_station_data_fails_startup(tmp_path, monkeypatch):
    from unittest.mock import Mock
    from backend.predictor import MODEL_FEATURES
    model_path = tmp_path / "legacy.pkl"
    model_path.touch()
    monkeypatch.setattr("joblib.load", lambda path: Mock(feature_names_in_=MODEL_FEATURES))
    with pytest.raises(FileNotFoundError, match='Station data'):
        MetroPredictor(model_path=model_path, data_path=tmp_path / 'missing.csv')
