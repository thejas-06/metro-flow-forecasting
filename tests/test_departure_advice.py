import pytest

from backend.profile import StationProfile
from backend.departures import compare_window
from scripts.evaluate_new_data import evaluate


def test_tied_hours_prefer_no_delay():
    assert compare_window([500, 500, 550]) == (0, 0)


def test_forecast_applies_calibrated_threshold():
    service = StationProfile()
    result = service.predict_24h_forecast('Indiranagar', '2025-09-25')
    rows = result['hourly_forecast']
    advice = result['departure_comparisons']
    assert [item['start_hour'] for item in advice] == list(range(7, 20))
    for item in advice:
        start = item['start_hour']
        chosen = item['lowest_hour']
        assert start <= chosen <= start + 2
        gain = rows[start]['predicted_boarding'] - rows[chosen]['predicted_boarding']
        assert gain == item['estimated_drop']
        assert item['suggest_change'] == (gain > service.departure_margin)


def test_external_score_excludes_old_dates_and_incomplete_windows(tmp_path):
    path = tmp_path / 'sample.csv'
    header = 'Date;Hour;Station;Ridership\n'
    path.write_text(header + '2025-09-30;7;Indiranagar;250\n')
    with pytest.raises(ValueError, match='only new observations'):
        evaluate(path)
    path.write_text(header + '2025-10-01;7;Indiranagar;250\n2025-10-01;9;Indiranagar;400\n')
    result = evaluate(path)
    assert result['rows'] == 2
    assert result['complete_windows'] == 0
