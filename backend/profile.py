"""Read-only, calendar-based forecasts from a validated, data-only artifact."""
import json
from bisect import bisect_right
from datetime import date
from math import isfinite
from pathlib import Path
from backend.departures import START_HOURS, compare_window

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = ROOT / 'models/station_profile.json'


class StationProfile:
    mode = 'station_weekly_profile'

    def __init__(self, path=DEFAULT_MODEL):
        self.model_path = Path(path)
        self.data_path = ROOT / 'data/station-hourly.csv'
        with self.model_path.open(encoding='utf8') as source:
            model = json.load(source)
        if model['version'] != 1 or not model['stations']:
            raise ValueError('Unsupported or empty station profile.')
        self.radii = model['radii']
        self.variant = model.get('report', {}).get('variant', 'weekly_mean')
        if self.variant != 'weekly_mean':
            self.mode = self.variant
        self.departure_margin = model.get('report', {}).get('departures', {}).get('margin')
        if self.departure_margin is not None and (not isinstance(self.departure_margin, int) or self.departure_margin < 0):
            raise ValueError('Invalid departure comparison margin.')
        if len(self.radii) != 4 or not all(isfinite(v) and v >= 0 for v in self.radii):
            raise ValueError('Invalid calibration radii.')
        self.model = model['stations']
        self.station_avg_map = {}
        for station, item in self.model.items():
            for key in ('board', 'exits'):
                values = item[key]
                if len(values) != 168 or not all(isfinite(v) and v >= 0 for v in values):
                    raise ValueError(f'Invalid weekly {key} profile for {station}.')
            if not isfinite(item['average']) or item['average'] < 0:
                raise ValueError(f'Invalid station average for {station}.')
            self.station_avg_map[station] = item['average']

    def get_stations(self):
        return [dict(name=name, avg_hourly_traffic=avg, estimated_daily_traffic=round(avg * 24),
                     traffic_tier=('High volume' if avg >= 750 else 'Moderate volume' if avg >= 300 else 'Low volume'))
                for name, avg in sorted(self.station_avg_map.items())]

    def _point(self, station, weekday, hour, observed=None):
        index = weekday * 24 + hour
        profile = self.model[station]
        count = round(profile['board'][index] if observed is None else observed)
        ratio = count / max(50., profile['average'])
        levels = [('NORMAL BOARDINGS', '#22C55E'), ('MODERATE BOARDINGS', '#EAB308'),
                  ('HEAVY BOARDINGS', '#F97316'), ('VERY HIGH BOARDINGS', '#EF4444')]
        label, color = levels[bisect_right([1.2, 1.8, 2.5], ratio)]
        return dict(hour=hour, time_label=f"{hour % 12 or 12}:00 {'AM' if hour < 12 else 'PM'}",
                    predicted_boarding=count, congestion_level=label, congestion_color=color,
                    is_peak_hour=weekday < 5 and (7 <= hour <= 10 or 17 <= hour <= 20),
                    exit_estimate=round(profile['exits'][index]))

    def predict_single(self, station, date_str, hour, **observations):
        weekday = date.fromisoformat(date_str).weekday()
        point = self._point(station, weekday, hour)
        count = point['predicted_boarding']
        radius = self.radii[bisect_right([50, 250, 1000], count)]
        return dict(**point, station=station, date=date_str, prediction_mode=self.mode,
                    station_avg_traffic=self.station_avg_map[station], is_weekend=weekday >= 5,
                    confidence_interval=dict(lower_bound=max(0, count-radius), upper_bound=count+radius,
                                             confidence_level='95% nominal', method='Calibration errors by estimated boarding volume'))

    def predict_24h_forecast(self, station, date_str, seed_midnight=None, **observations):
        day = date.fromisoformat(date_str)
        points = [self._point(station, day.weekday(), h, seed_midnight if h == 0 else None)
                  for h in range(24)]
        peak = max(points, key=lambda point: point['predicted_boarding'])
        total = sum(point['predicted_boarding'] for point in points)
        comparisons = []
        counts = [point['predicted_boarding'] for point in points]
        for start in START_HOURS:
            offset, drop = compare_window(counts[start:start+3])
            comparisons.append(dict(start_hour=start, lowest_hour=start+offset, estimated_drop=drop,
                                    suggest_change=self.departure_margin is not None and drop > self.departure_margin))
        return dict(station=station, date=date_str, day_name=day.strftime('%A'),
                    prediction_mode=self.mode, is_weekend=day.weekday() >= 5,
                    total_daily_predicted=total, peak_hour=peak['hour'], peak_time_label=peak['time_label'],
                    peak_passengers=peak['predicted_boarding'], average_hourly_passengers=total // 24,
                    hourly_forecast=points, departure_comparisons=comparisons)
