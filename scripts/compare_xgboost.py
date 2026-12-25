"""Compare calendar and history-informed XGBoost against the served weekly mean.

Run python -m scripts.compare_xgboost from the repository root.
"""
import json

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder
from xgboost import XGBRegressor

from backend.calendar_model import calendar_features
from scripts.train_calendar_model import ROOT, load_boardings, metrics
from scripts.train_profile import profiles, predictions


def history_features(table, rows):
    """Summaries from completed training dates, frozen at the forecast origin."""
    station = rows.Station.to_numpy()
    dow = rows.Date.dt.dayofweek.to_numpy()
    hour = rows.Hour.to_numpy()
    result = pd.DataFrame({'dow': dow, 'hour': hour})
    for offset, name in [(0, 'weekly'), (-1, 'preceding_hour'), (1, 'following_hour')]:
        # Adjacent-hour entries are historical typical values, never live counts.
        day = (dow + (hour + offset) // 24) % 7
        index = pd.MultiIndex.from_arrays([station, day, (hour + offset) % 24])
        result[name] = table.reindex(index).to_numpy()
    hourly = table.groupby(level=['Station', 'Hour']).mean()
    result['hourly'] = hourly.reindex(pd.MultiIndex.from_arrays([station, hour])).to_numpy()
    result['station_mean'] = rows.Station.map(table.groupby(level='Station').mean()).to_numpy()
    return result


def compare(fit, future):
    table = profiles(fit, 'weekly_mean')
    result = {'Weekly mean': predictions(table, future)}
    calendar = make_pipeline(ColumnTransformer([
        ('station', OneHotEncoder(handle_unknown='ignore'), ['Station']),
        ('calendar', 'passthrough', ['Hour', 'DayOfWeek', 'Is_Weekend'])
    ]), XGBRegressor(n_estimators=300, max_depth=6, learning_rate=.06, subsample=.9,
                     colsample_bytree=.9, random_state=42, n_jobs=2))
    calendar.fit(calendar_features(fit), fit.Ridership)
    result['Calendar XGBoost'] = calendar.predict(calendar_features(future))

    # Build the training matrix in chronological blocks. Each training label
    # is paired with features built entirely before that block began.
    dates = sorted(fit.Date.unique())
    matrices, labels = [], []
    for start in range(7, len(dates), 3):
        earlier = fit[fit.Date < dates[start]]
        block = fit[fit.Date.isin(dates[start:start + 3])]
        matrix = history_features(profiles(earlier, 'weekly_mean'), block)
        seen = matrix.weekly.notna().to_numpy()
        matrices.append(matrix[seen])
        labels.append(block.Ridership.to_numpy()[seen])
    x = pd.concat(matrices, ignore_index=True)
    y = np.concatenate(labels)
    ahead = history_features(table, future)
    for depth in (2, 4):
        booster = XGBRegressor(max_depth=depth, n_estimators=140, learning_rate=.04,
                               min_child_weight=25, reg_lambda=10, n_jobs=2, random_state=42)
        booster.fit(x, y - x.weekly.to_numpy())
        result[f'Weekly mean + XGBoost depth {depth}'] = ahead.weekly.to_numpy() + booster.predict(ahead)
    return {name: np.maximum(0, np.rint(p)).astype(int) for name, p in result.items()}


def run():
    raw = load_boardings(ROOT / 'data/station-hourly.csv')
    dates = sorted(raw.Date.unique())
    train = raw[raw.Date < dates[-20]]
    dates_fit = sorted(train.Date.unique())
    folds = []
    for end in range(len(dates_fit) - 12, len(dates_fit), 4):
        past = train[train.Date < dates_fit[end]]
        val = train[train.Date.isin(dates_fit[end:end + 4])]
        forecasts = compare(past, val)
        folds.append({name: metrics(val.Ridership, p) for name, p in forecasts.items()})
    # All three folds have the same date count; pool by actual row counts.
    sizes = [int(train.Date.isin(dates_fit[i:i+4]).sum())
             for i in range(len(dates_fit)-12, len(dates_fit), 4)]
    pooled = {name: float(np.sqrt(np.average([f[name]['rmse']**2 for f in folds], weights=sizes)))
              for name in folds[0]}
    winner = min(pooled, key=pooled.get)
    replay = raw[raw.Date >= dates[-10]]
    forecasts = compare(train, replay)
    return dict(validation_rmse=pooled, validation_winner=winner, folds=folds,
                replay_start=str(replay.Date.min().date()), replay_end=str(replay.Date.max().date()),
                replay_rows=len(replay), replay={n: metrics(replay.Ridership, p) for n,p in forecasts.items()})


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
