"""Score a later semicolon-delimited boarding export against the frozen app."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from backend.profile import DEFAULT_MODEL, StationProfile
from scripts.train_calendar_model import load_boardings, metrics
from scripts.train_profile import window_outcomes


def evaluate(data_path, model_path=DEFAULT_MODEL):
    model_path = Path(model_path)
    artifact = model_path.read_bytes()
    replay_end = pd.Timestamp(json.loads(artifact)['report']['partitions']['replay'][1])
    frame = load_boardings(data_path)
    if frame.empty or frame.Date.min() <= replay_end:
        raise ValueError(f'Provide only new observations after {replay_end.date()}.')
    if (frame.Ridership % 1 != 0).any() or (frame.Date != frame.Date.dt.normalize()).any():
        raise ValueError('Provide calendar dates and whole passenger counts.')
    service = StationProfile(model_path)
    unseen = sorted(set(frame.Station) - set(service.station_avg_map))
    if unseen:
        raise ValueError(f'Reconcile station names or explicitly evaluate new stations separately: {unseen}')
    # Score through the same serving function, once per distinct calendar key.
    cache = {}
    pred, covered = [], []
    for row in frame.itertuples():
        key = (row.Station, row.Date.weekday(), row.Hour)
        if key not in cache:
            cache[key] = service.predict_single(row.Station, row.Date.date().isoformat(), int(row.Hour))
        point = cache[key]
        pred.append(point['predicted_boarding'])
        band = point['confidence_interval']
        covered.append(band['lower_bound'] <= row.Ridership <= band['upper_bound'])
    windows = window_outcomes(frame, pred)
    margin = service.departure_margin
    suggested = windows[windows.estimated_drop > margin] if margin is not None else windows.iloc[:0]
    hourly = metrics(frame.Ridership, np.asarray(pred))
    if not np.isfinite(hourly['r2']) or frame.Ridership.nunique() < 2:
        hourly['r2'] = None  # Undefined for one row or a constant target.
    return dict(model_sha256=hashlib.sha256(artifact).hexdigest(), rows=len(frame),
                dates=frame.Date.nunique(), stations=frame.Station.nunique(),
                start=str(frame.Date.min().date()), end=str(frame.Date.max().date()),
                hourly=hourly, range_coverage=float(np.mean(covered)),
                complete_windows=len(windows), suggested_moves=len(suggested),
                actually_quieter=int((suggested.actual_drop > 0).sum()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('boarding_csv', type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.boarding_csv), indent=2))
