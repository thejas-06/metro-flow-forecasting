# Historical audit of the original implementation — 26 November 2026

The findings and commands below describe the earlier application. The current release uses a validated JSON station profile and revised notebooks. See [the current README](README.md) for training, startup and accuracy results.

All six existing notebooks were inspected as JSON/code and left unchanged.
They were not re-executed. Existing model binaries, including the three models
already untracked at the start of this review, were not overwritten.

## Findings

| Priority | Location | Evidence and consequence | Resolution |
|---|---|---|---|
| Critical | Notebook 06, cell 9 | `rolling(window=3)` includes the current `Boarding_Count`; cell 18 passes test targets into that transformer. The reported R² 0.9955 is contaminated by target leakage. | Preserved notebook for reference; added independent training/evaluation without target-derived input features. Do not use this score as forecasting accuracy. |
| High | Notebooks 02/03, merge and fill cells | 3,336 exit-only records become invented zero boarding labels. Missing logging is not evidence of zero demand. | New training reads only observed boarding labels and rejects missing/duplicate observations. Old processed data remains historical. |
| High | Notebooks 03/06, lag cells; 05, sequence creation | Row shifts assume uninterrupted hourly records. Every station has a 13-day gap; some have additional gaps. `shift(24)` therefore does not always mean yesterday. LSTM sequences can cross gaps. | Candidate uses only calendar inputs and avoids this assumption. Future autoregressive retraining must join exact timestamps and reject discontinuous sequences. |
| High | Notebook 03, cells 39–40 | Station target means are computed before train/test split, including holdout targets. | Candidate station means and historical baseline are fitted on training only. Legacy artifact remains affected and requires retraining to eliminate leakage. |
| High | Notebook 04, cell 21 | `cv=3` on station-sorted regression rows is ordinary K-fold, not time-forward validation; future dates can train earlier validation rows. | New candidate has fixed parameters and whole-date train/calibration/test partitions. Future tuning needs expanding date folds within training only. |
| High | Notebooks 04/06 and backend predictor | Training sees contemporaneous exits and observed historical lags; live requests replace these with heuristics. Offline one-step metrics do not measure a recursively simulated day. | Corrected rolling mean/std and peak-hour mismatches; added optional calendar candidate with identical training/serving inputs. Legacy default explicitly reports `legacy_heuristic`. |
| High | Notebook 06 serialization and documentation | Pipeline classes live in notebook `__main__`; loading the artifact in a fresh process raises `AttributeError`. API actually loads `xgboost_tuned_model.pkl`, not this pipeline. | Removed the deployment claim from root documentation. Candidate serializes ordinary sklearn/XGBoost objects with version metadata. Original pipeline is untouched. |
| Medium | Notebook 05, cells 5/7/11/15/17 | Validation is the tail of station-concatenated sequences rather than a common future date range. First 24 test rows per station are omitted, so XGBoost comparison uses different rows. CSV exports scaled `Boarding_Count` beside unscaled predictions; scalers are not exported with the Keras model. | Documented; do not deploy the LSTM artifact or reuse its CSV labels without rebuilding the workflow. Existing notebook/exports retained. |
| High | Backend startup | Module-level singleton loaded artifacts during import, then lifespan loaded them again; paths depended on working directory. | Removed singleton, used package imports and repository-relative default paths. Missing station data now fails clearly instead of inventing three fallback stations. |
| Medium | Backend forecast | At hour 0, the previous lag was a midnight seed and the two-hour lag was 23:00. Rolling features mixed yesterday's same hour into a three-hour window and used population std. | Explicit previous-day 21:00/22:00/23:00 seeds; optional observed midnight replaces hour 0. Three preceding hours and sample std now match Notebook 03. Added optional `lag_3h`. |
| Medium | Backend contracts | Nullable prior-hour seeds could reach arithmetic and trigger 500; booleans/string hours were coerced; internal exception text leaked. | Strict integer hour/exit validation; nonnullable past seeds; server-side exception logging and generic 500 responses. |
| Medium | Uncertainty and congestion | `1.96 × RMSE` was presented as a 95% confidence interval without calibration. Relative boarding volume does not measure platform/train crowding. | Legacy range explicitly uncalibrated; candidate uses independent calibration residuals and reports observed test coverage. Dashboard states data age and absence of live occupancy measurements. |
| Medium | Frontend | Failed requests only logged to console, stale results persisted, late modal responses could update another station, local browser time could differ from Bengaluru. | Visible errors, bounded request timeout, readable validation messages, hidden stale results, modal request IDs, Bengaluru time. Missing chart library no longer prevents the forecast table rendering. |
| Medium | Security/tests | Rate limiter silently disabled if missing; API tests assumed today's date was a weekday. | Required limiter import, fixed test date, additional API and feature-contract regression tests. CSP allows documented API UI assets. |

Notebook 01 performs useful source exploration, but its row difference alone does
not justify imputing zeros later. Notebook 02 inherits that imputation in its EDA.
Notebook 04 correctly detects/removes `Boarding_Capped` from its final model; the
initial XGBoost experiment with that target proxy must not be used as a benchmark.
Its reported WMAPE comparison is peak-hour-only, although older documentation
called it system-wide. Notebook 06 uses a different split, so its historical
scores also cannot be compared directly to Notebook 04 even without leakage.

## Data inspected

- Boarding: 92,280 observations; exits: 95,616; 83 stations each.
- Date coverage: 2025-08-01 through 2025-09-30, with gaps.
- No duplicate station/date/hour keys or null cells in either raw file.
- The outer merge has 92,280 matched and 3,336 exit-only keys.
- Default station daily estimates now multiply the all-hours mean by 24, not 18.

## Reproducible evaluation

Run from the repository root:

```powershell
.\.venv\Scripts\python.exe -m scripts.train_calendar_model
```

This creates separate files under `models/calendar_candidate/`. It does not
modify notebooks or their exported models. Training uses the first 60% of
observed dates, calibration the next 20%, and final testing the remaining 20%.
Every station on a date belongs to the same partition. No tuning was performed
against the final test results.

| Partition | Dates | Rows |
|---|---|---:|
| Training | August 1–September 10, 2025 | 52,440 |
| Calibration | September 11–20, 2025 | 19,920 |
| Test | September 21–30, 2025 | 19,920 |

| Model | Test RMSE | Test MAE | Test R² | Test WMAPE |
|---|---:|---:|---:|---:|
| Calendar-only XGBoost candidate | 167.47 | 91.92 | 0.8779 | 25.73% |
| Train-only station/day-of-week/hour mean | 102.44 | 47.95 | 0.9543 | 13.42% |

The simple baseline wins this evaluation. The candidate is **not promoted** to
the default serving model. Its 95% nominal residual range had 96.12% empirical
test coverage, with a global half-width of 375.25 passengers. This is a pooled
historical result, not a guarantee for each station or future dates. The report
records the source checksum and library versions in `calendar_evaluation.json`.

For explicit experimentation only, the API supports this separate candidate:

```powershell
$env:METRO_MODEL_PATH = (Resolve-Path 'models/calendar_candidate/calendar_candidate.joblib').Path
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
# In a later shell session, or after stopping the server:
Remove-Item Env:METRO_MODEL_PATH
```

The candidate ignores lag/exit inputs because it uses only station and calendar
features. `seed_midnight`, if supplied, is an observed override even in candidate
mode. Default serving remains the existing tuned model with corrected feature
construction, but neither its heuristic forecasts nor predictions for 2026/2027
have a validated out-of-time accuracy estimate. Model binaries are trusted local
artifacts; do not load arbitrary downloaded pickle/joblib files.

## Verification and remaining work

Run Python checks with `python -m pytest -q` and frontend behavior checks with
`node --test tests/frontend.test.mjs`. Tests cover lag statistics, midnight seed
alignment, strict validation, leakage-free candidate inputs, chronological splits,
missing labels, import-time loading, API behavior and UI request handling.

Final verification: **30 Python tests passed**, **4 frontend behavior tests passed**,
JavaScript syntax checks passed, and `git diff --check` is clean. The opt-in
candidate loaded in a fresh process and its single-hour/day forecasts agreed
for all 24 hours at the checked station. All six original notebook SHA256
checksums match their values before the changes.

The Windows sandbox blocks the socket pair used by FastAPI's TestClient, so API
tests need an unrestricted local run in this environment. A Starlette/httpx
deprecation warning remains; it did not fail the tests.

Next modeling work should use expanding date validation, compare a deployable
historical-profile baseline, and evaluate one-step and fixed-origin 24-hour
forecasts separately on identical observed rows. Add newer data before claiming
current service accuracy. A full LSTM retraining, original artifact replacement,
and real browser visual/accessibility review were not performed in this audit.
