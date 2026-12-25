# Namma Metro passenger demand

Compare hourly boarding estimates at 83 Bengaluru stations. Riders can compare departure times within a three-hour window. A class or planning team can inspect hourly volumes, peak periods and uncertainty using the same forecast data.

## Run locally

From the project root in Windows PowerShell, using Python 3.11:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open [the dashboard](http://localhost:8000), [API documentation](http://localhost:8000/docs) or [readiness endpoint](http://localhost:8000/health). Startup reads the packaged JSON profile. The dashboard loads its scripts, styling and charts locally.

## Accuracy in the available data

**Correction to the earlier README.** We withdrew the previously reported R² of 0.9955 because the old pipeline included the target hour’s actual boarding count in its rolling features. The results below come from replaying the weekly model used by the dashboard. [Details of the original evaluation error](PROJECT_AUDIT.md)

Five calendar-based rules and three truncated-SVD matrix factorization models were compared on three expanding-date validation folds. The mean for each station, day of week and hour had the lowest pooled squared error. This rule also gives a usable forecast before any same-day passenger counts arrive.

| Historical replay, September 21–30, 2025 | Result |
|---|---:|
| Station-hours | 19,920 |
| Mean absolute error | 47.95 boardings per hour |
| RMSE | 102.44 boardings per hour |
| WMAPE | 13.42% |
| Peak-hour mean absolute error | 92.29 boardings per hour |
| Daily total WMAPE across 830 station-days | 7.64% |
| Observations inside the nominal 95% hourly range | 95.80% |

The fit used 52,440 observed boarding counts through September 10. September 11–20 provided interval calibration. All 24 hours of a station-day can be forecast in advance. Validation and replay keep entire dates together. The September replay period had already been examined in the earlier project audit. Independent validation requires newer observations.

The records span August–September 2025 and include a 13-day gap. The model predicts typical entries. It has no measurements of queues, carriage capacity, delays or special events. Use an operator timetable for current service hours. Interval coverage and forecast error can vary by station and season.

## Reproduce the results

### XGBoost comparison

We evaluated XGBoost for passenger demand forecasting and deployed the station-specific weekly mean. For a Thursday at 9 AM, this predictor uses previous Thursday 9 AM observations at the requested station. The comparison uses the same three chronological validation folds and the same 19,920 September replay rows. Two additional XGBoost regressors learned corrections to the weekly mean from earlier station profiles. Historical features for their training examples use only dates before the corresponding block.

| Method | Pooled validation RMSE | September replay MAE (boardings/hour) |
|---|---:|---:|
| Weekly mean | 83.92 | 47.95 |
| Calendar XGBoost | 177.67 | 91.92 |
| Weekly mean plus XGBoost correction (depth 2) | 93.90 | 49.66 |
| Weekly mean plus XGBoost correction (depth 4) | 96.71 | 50.14 |

Run `python -m scripts.compare_xgboost` to reproduce the comparison. The original XGBoost experiment also used contemporaneous exits and observed recent boardings. That experiment measures a different input scenario from a rider planning ahead.

### Training and tests

```powershell
.\.venv\Scripts\python.exe -m scripts.train_profile
.\.venv\Scripts\python.exe -m pytest -q
node --test tests/frontend.test.mjs
```

Training validates raw station-hour records, selects the rule by validation RMSE, calibrates error ranges, and writes the complete artifact by atomic replacement. Restart the service after rebuilding. The artifact includes station profiles, four calibration radii, fold scores and replay metrics. Files from earlier pickle-based experiments are retained for research. The API loads JSON only.

[Notebook walkthrough](notebooks/README.md) · [Backend](backend/README.md) · [Dashboard](frontend/README.md) · [Earlier project audit](PROJECT_AUDIT.md)

## Running a service

Install only `requirements-runtime.txt` when serving the packaged model. Bind Uvicorn to loopback behind a TLS reverse proxy, configure trusted proxy addresses for the deployment, and monitor `/health`, error rates and request latency. The default in-memory rate limits apply per process. Size the service with load tests and configure a shared limiter or gateway before using multiple workers. The repository has been tested locally. Public hosting, load capacity and the accuracy of forecasts for current service conditions require deployment-specific validation.

## Which model and why?

Truncated singular value decomposition (SVD) learns common demand patterns from a station-by-hour-of-week matrix. We normalized each station by its mean volume, fitted ranks 4, 8 and 16 using only earlier dates, then restored the original scale. Their pooled validation RMSEs were 127.41, 97.71 and 86.89 respectively. The station-specific weekly mean scored 83.92. This compares eight candidates in the training script, alongside the separate XGBoost experiments. These results apply to the available 48 dates.

## Does waiting for a later hour help?

For start times 07:00–19:00, the app compares the earliest departure and the next two hours. It suggests a delay only when the estimated drop exceeds 80 entries, the 90th percentile of overestimation errors on candidate delays in the calibration period. Other windows remain available in the hourly table. In the September replay, 3,472 of 3,597 suggestions led to an hour with fewer recorded entries, out of 10,790 eligible windows. Windows overlap. This is a retrospective comparison against taking the first hour, not a passenger trial or a guarantee about queues or seats.

## Obtaining and evaluating more data

[OpenCity’s BMRCL collection](https://data.opencity.in/dataset/bmrcl-station-wise-ridership-data) has station-hour workbooks and a station-code mapping. Its listed August and September 2025 dates overlap the local files. The [original RTI request and data notes](https://github.com/Vonter/bmrcl-ridership-hourly/blob/main/DATA.md) illustrate how these fields were obtained. For additional months contact BMRCL through its [official RTI contact listing](https://english.bmrc.co.in/contact/).

Suggested request: “Please provide existing aggregate station-wise hourly passenger entry and exit counts, from 1 October 2025 to 31 October 2026, in CSV or XLSX if available. Please include service date, local hour, station code and name, entry count, exit count, and any available notes identifying missing records, station openings or closures. No passenger identifiers are requested.”

Preserve the original files, units and station codes. Reconcile station renames, duplicates, partial days and the operator’s definition of a service day before preparing a boarding CSV. The scorer accepts semicolon-separated Date;Hour;Station;Ridership with local calendar dates and integer entry counts. Evaluate the frozen model before adding new records to training:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_new_data path/to/new_boardings.csv
```

Use complete later months to compare challengers in date order, keeping the newest month untouched until selection is complete. Report hourly errors, peak performance, interval coverage, and both the fraction of windows receiving advice and how often suggested moves were quieter. Validate current timetables before using the application as an operational travel planner.
