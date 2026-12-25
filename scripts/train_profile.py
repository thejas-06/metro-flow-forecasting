"""Select a station demand profile with expanding-date validation and export JSON."""
import hashlib
import json
import math
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd

from scripts.train_calendar_model import ROOT, load_boardings, metrics
from backend.departures import START_HOURS, compare_window

# (days pooled by type, weight of the pooled estimate, half-life in days)
VARIANTS = {
    'weekly_mean': (False, 0., None),
    'weekday_sat_sun': (True, 1., None),
    'weekly_partial_pool': (True, .5, None),
    'recent_partial_pool': (True, .5, 14),
    'recent_weekly': (False, 0., 14),
}
DEFAULT_OUTPUT = ROOT / 'models/station_profile.json'
SVD_RANKS = {'svd_rank_4': 4, 'svd_rank_8': 8, 'svd_rank_16': 16}


def profiles(frame, variant):
    if variant in SVD_RANKS:
        # Rows are stations, columns are the 168 hours of a week. Share patterns
        # across stations while preserving each station's boarding-volume scale.
        weekly = profiles(frame, 'weekly_mean')
        matrix = weekly.to_numpy().reshape(-1, 168)
        scale = np.maximum(matrix.mean(axis=1, keepdims=True), 1.)
        u, singular, vh = np.linalg.svd(matrix / scale, full_matrices=False)
        rank = SVD_RANKS[variant]
        fitted = ((u[:, :rank] * singular[:rank]) @ vh[:rank]) * scale
        return pd.Series(np.maximum(0., fitted).ravel(), index=weekly.index)
    separate_weekends, pool_weight, half_life = VARIANTS[variant]
    data = frame.assign(dow=frame.Date.dt.dayofweek)
    data['type'] = data.dow.clip(lower=4) if separate_weekends else 0
    data['weight'] = 1. if half_life is None else 2. ** (-(data.Date.max() - data.Date).dt.days / half_life)
    data['weighted'] = data.Ridership * data.weight

    def averages(keys):
        sums = data.groupby(keys)[['weighted', 'weight']].sum()
        return sums.weighted / sums.weight

    weekly = averages(['Station', 'dow', 'Hour'])
    pooled = averages(['Station', 'type', 'Hour'])
    hourly = averages(['Station', 'Hour'])
    index = pd.MultiIndex.from_product([sorted(data.Station.unique()), range(7), range(24)],
                                       names=['Station', 'dow', 'Hour'])
    keys = index.to_frame(index=False)
    keys['type'] = keys.dow.clip(lower=4) if separate_weekends else 0
    group = pooled.reindex(pd.MultiIndex.from_frame(keys[['Station', 'type', 'Hour']])).to_numpy()
    fallback = hourly.reindex(pd.MultiIndex.from_frame(keys[['Station', 'Hour']])).to_numpy()
    group = np.where(np.isnan(group), fallback, group)
    day = weekly.reindex(index).to_numpy()
    values = (1 - pool_weight) * np.where(np.isnan(day), group, day) + pool_weight * group
    if not np.isfinite(values).all():
        raise ValueError('Each fitted station needs observations for every hour.')
    return pd.Series(values, index=index)


def predictions(table, frame):
    index = pd.MultiIndex.from_arrays([frame.Station, frame.Date.dt.dayofweek, frame.Hour])
    pred = table.reindex(index).to_numpy()
    if not np.isfinite(pred).all():
        raise ValueError('Evaluation contains an unknown station or hour.')
    return np.rint(pred).astype(int)


def validate(frame):
    dates = sorted(frame.Date.unique())
    scores = {}
    for name in (*VARIANTS, *SVD_RANKS):
        folds = []
        for end in (len(dates) - 12, len(dates) - 8, len(dates) - 4):
            fit = frame[frame.Date < dates[end]]
            val = frame[frame.Date.isin(dates[end:end + 4])]
            pred = predictions(profiles(fit, name), val)
            folds.append(dict(start=str(val.Date.min().date()), end=str(val.Date.max().date()),
                              rows=len(val), **metrics(val.Ridership, pred)))
        scores[name] = folds
    # Pool squared errors across folds, weighting by the number of observations.
    def loss(name):
        return sum(f['rows'] * f['rmse'] ** 2 for f in scores[name])
    return min(scores, key=loss), scores


def band_index(pred):
    return np.searchsorted([50, 250, 1000], pred, side='right')


def calibrate(actual, pred):
    residuals = np.abs(np.asarray(actual) - pred)
    radii = []
    for group in range(4):
        sample = residuals[band_index(pred) == group]
        if len(sample) < 20:
            sample = residuals
        rank = min(len(sample), math.ceil(.95 * (len(sample) + 1)))
        radii.append(int(np.partition(sample, rank - 1)[rank - 1]))
    return radii


def window_outcomes(frame, pred):
    rows = []
    for _, group in frame.assign(pred=pred).groupby(['Station', 'Date']):
        day = group.set_index('Hour').reindex(range(24))
        forecast = day.pred.to_numpy()
        actual = day.Ridership.to_numpy()
        for start in START_HOURS:
            if not np.isfinite(actual[start:start+3]).all():
                continue
            offset, gain = compare_window(forecast[start:start+3])
            rows.append((offset, gain, actual[start] - actual[start+offset]))
    return pd.DataFrame(rows, columns=['delay', 'estimated_drop', 'actual_drop'])


def train(output=DEFAULT_OUTPUT):
    boarding_path = ROOT / 'data/station-hourly.csv'
    data = load_boardings(boarding_path)
    dates = sorted(data.Date.unique())
    if len(dates) < 40:
        raise ValueError('Need 40 observed dates for validation, calibration and replay.')
    train_end, test_start = dates[-20], dates[-10]
    fit = data[data.Date < train_end]
    cal = data[data.Date.between(train_end, test_start, inclusive='left')]
    test = data[data.Date >= test_start]
    winner, folds = validate(fit)
    table = profiles(fit, winner)
    calibration_pred = predictions(table, cal)
    radii = calibrate(cal.Ridership, calibration_pred)
    windows = window_outcomes(cal, calibration_pred)
    delays = windows[windows.delay > 0]
    # Margin is set before replay using overestimation errors on candidate moves.
    margin = (max(0, int(np.quantile(delays.estimated_drop - delays.actual_drop, .9, method='higher')))
              if len(delays) else None)
    pred = predictions(table, test)
    exits = load_boardings(ROOT / 'data/station-hourly-exits.csv')
    exit_table = profiles(exits[exits.Date < train_end], winner)
    scored = test.assign(pred=pred)
    daily = scored.groupby(['Station', 'Date']).agg({'Ridership':'sum', 'pred':'sum', 'Hour':'count'})
    daily = daily[daily.Hour == 24]
    weekdays = test.Date.dt.dayofweek < 5
    peak = weekdays & (test.Hour.between(7, 10) | test.Hour.between(17, 20))
    coverage = np.abs(test.Ridership.to_numpy() - pred) <= np.asarray(radii)[band_index(pred)]
    replay = window_outcomes(test, pred)
    moves = replay[replay.estimated_drop > margin] if margin is not None else replay.iloc[:0]
    report = {
        'variant': winner, 'validation': folds, 'boarding_sha256': hashlib.sha256(boarding_path.read_bytes()).hexdigest(),
        'partitions': {name: [str(part.Date.min().date()), str(part.Date.max().date()), len(part)]
                       for name, part in [('fit', fit), ('calibration', cal), ('replay', test)]},
        'hourly': metrics(test.Ridership, pred), 'coverage': float(coverage.mean()),
        'peak_hours': metrics(test.Ridership[peak], pred[peak]),
        'daily_totals': metrics(daily.Ridership, daily.pred), 'complete_station_days': len(daily),
        'weekly_baseline': metrics(test.Ridership, predictions(profiles(fit, 'weekly_mean'), test)),
        'departures': {'margin': margin, 'windows': len(replay), 'suggested_moves': len(moves),
                       'actually_quieter': int((moves.actual_drop > 0).sum()),
                       'median_observed_drop': float(moves.actual_drop.median()) if len(moves) else None},
    }
    artifact = {'version': 1, 'report': report, 'radii': radii, 'stations': {}}
    for station, avg in fit.groupby('Station').Ridership.mean().items():
        artifact['stations'][station] = dict(average=avg, board=table.loc[station].tolist(),
                                             exits=exit_table.loc[station].round(4).tolist())
    output = Path(output)
    output.parent.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(mode='w', dir=output.parent, delete=False, encoding='utf8') as temp:
        json.dump(artifact, temp, allow_nan=False, separators=(',', ':'))
    Path(temp.name).replace(output)
    return report


if __name__ == '__main__':
    print(json.dumps(train(), indent=2))
