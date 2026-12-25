"""Forecast features available before travel, shared by training and serving."""

import pandas as pd


def calendar_features(frame):
    dates = pd.to_datetime(frame['Date'], errors='raise')
    return pd.DataFrame({
        'Station': frame['Station'],
        'Hour': frame['Hour'].astype(int),
        'DayOfWeek': dates.dt.dayofweek,
        'Is_Weekend': (dates.dt.dayofweek >= 5).astype(int),
    }, index=frame.index)
