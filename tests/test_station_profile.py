import json

import pytest

from backend.profile import DEFAULT_MODEL, StationProfile
from scripts.train_profile import calibrate
import numpy as np


def test_served_day_and_single_agree_at_volume_transitions():
    service = StationProfile()
    for date in ('2025-09-26', '2025-09-27', '2025-09-28'):
        day = service.predict_24h_forecast('Indiranagar', date)
        for point in day['hourly_forecast']:
            single = service.predict_single('Indiranagar', date, point['hour'])
            assert point['predicted_boarding'] == single['predicted_boarding']
            band = single['confidence_interval']
            assert 0 <= band['lower_bound'] <= point['predicted_boarding'] <= band['upper_bound']
        assert day['total_daily_predicted'] == sum(p['predicted_boarding'] for p in day['hourly_forecast'])


def test_midnight_observation_only_replaces_midnight():
    service = StationProfile()
    day = service.predict_24h_forecast('Indiranagar', '2025-09-27')
    seeded = service.predict_24h_forecast('Indiranagar', '2025-09-27', seed_midnight=100)
    assert seeded['total_daily_predicted'] == day['total_daily_predicted'] - day['hourly_forecast'][0]['predicted_boarding'] + 100
    assert seeded['hourly_forecast'][1:] == day['hourly_forecast'][1:]


def test_invalid_profile_rejected_before_serving(tmp_path):
    artifact = json.loads(DEFAULT_MODEL.read_text(encoding='utf8'))
    artifact['stations']['Indiranagar']['board'].pop()
    path = tmp_path / 'invalid.json'
    path.write_text(json.dumps(artifact))
    with pytest.raises(ValueError, match='Invalid weekly'):
        StationProfile(path)


def test_interval_fallback_for_sparse_prediction_band():
    # Pooled errors cover sparse bands. A populated band uses its own errors.
    pred = np.array([100]*100 + [2000]*10)
    actual = pred + np.array([2]*100 + [15]*10)
    assert calibrate(actual, pred) == [15, 2, 15, 15]
