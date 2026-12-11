# Stage-aware benchmark

The sparse-evidence candidate did not earn promotion. It worsened pre-grid winner log loss and expected-finishing-rank MAE against both today's default control and the existing recent-form baseline. Production defaults, fitting, forecast implementation, previous forecasts and baselines, and frontend files remain unchanged.

This is an opt-in engine research command using only local F1DB `v2026.23.0`. Full per-race probabilities and exposure weights are in `outputs/stage-benchmark-2023-2026.json`. The compact report, source/code hashes and verification evidence are in `verification/stage-benchmark-summary.json`. Existing hashes were captured in `verification/stage-benchmark-control-snapshot.json` before implementation.

## Previously reviewed 2025–26 diagnostics

All rows use the same **46 races**. Lower log loss and rank MAE are better; higher accuracy is better.

| Stage | Method | Winner log loss | Top-pick accuracy | Rank MAE |
|---|---|---:|---:|---:|
| Pre-grid | Current default control | 2.2325 | 28.26% | 4.2071 |
| Pre-grid | Recent form | **1.8646** | **30.43%** | **3.6688** |
| Pre-grid | Sparse-evidence shrinkage | 2.5433 | 26.09% | 4.5540 |
| Post-grid | Unchanged control | **1.7099** | 45.65% | 3.4863 |
| Post-grid | Grid-only | 1.8383 | **65.22%** | **3.4527** |

Shrinkage versus control: log loss +0.3107, accuracy -2.17 percentage points, rank MAE +0.3469. Post-grid control versus grid-only: log loss -0.1284, accuracy -19.57 percentage points, rank MAE +0.0335. These are paired differences on identical races.

The source has 47 races in 2025–26, but **Spain 2025 (1134, June 1)** assigns numbered grid slot 14 to both Lance Stroll and Oliver Bearman. The existing forecast-request validator rejects duplicate slots. The benchmark excludes this race from both scored stages, without repairing or renumbering the source. As in today's engine, its classification still updates the prior-race fit afterward. This preserves later control/baseline outputs and is a disclosed control limitation, not a new cleaning policy. It explains why these matched aggregates differ from earlier 47-race summaries.

## Earlier historical comparison

| Stage | Method | Winner log loss | Top-pick accuracy | Rank MAE |
|---|---|---:|---:|---:|
| Pre-grid | Current default control | 1.8330 | 53.33% | 3.6818 |
| Pre-grid | Recent form | **1.5145** | **55.56%** | **3.4290** |
| Pre-grid | Sparse-evidence shrinkage | 2.2520 | 53.33% | 4.0695 |
| Post-grid | Unchanged control | **1.5094** | **60.00%** | **3.2156** |
| Post-grid | Grid-only | 1.9194 | 53.33% | 3.2771 |

These are 45 matched races in 2023–24; Singapore 2023 fails the existing roster/result gate. Earlier unusable training races are also logged. This period was previously examined in calibration work. Neither cohort is a fresh holdout. All 2025–26 results are explicitly previously reviewed diagnostics. No settings were selected from these scores and there was no second candidate iteration.

## Fixed protocol

The control is today's uncalibrated `Config()`, including temperature 0.30; no calibration artifact is loaded. All methods use seed **42 + race ID**, **8,192 samples**, common entrants and a common chronological fitted state. Training begins with local history from 2014. Predictions precede every target-race update, and each record saves `training_through`. Earlier evaluated outcomes can train later races, never earlier ones.

Pre-grid supplies only actual recorded driver and constructor entries: target grid numbers and pit-lane flags are stripped from every pre-grid call. Recent form is the established strong EWMA baseline: weight 0.25 on a newly observed centered finish-rank score and 0.75 on its previous estimate, with existing annual/regulation retention and temperature. It is neither weakened nor retuned here. Post-grid runs only the original control and grid-only baseline. Pit-lane starters retain null numbered positions; official gaps remain intact; no pit-lane penalty is invented.

The one candidate changes **prediction-time driver and constructor means only**, sharing the control fit, covariance and temperature:

`candidate = field_average + n / (n + 4) * (control_estimate - field_average)`

Driver field average is over entered drivers; constructor field average is over unique entered constructors. Exposure uses the previous eight usable training races with weight `0.5 ** (age_in_races / 4)`; the latest race has age zero. Constructors receive at most one exposure per weekend, not one per car. Driver effective exposure is `0.25 * recent_driver_exposure + 0.75 * current_constructor_tenure_exposure`. Tenure counts the most recent consecutive observed assignments to the current constructor, stopping at the first earlier different constructor. Transferred drivers retain a quarter of general recent evidence; rookies have zero driver exposure. These are regularization weights, not formal independent-sample effective sizes.

Evidence resets at the control's existing coarse 2017, 2022 and 2026 regulation boundaries, including transitions across multiple years. The control's own regulation retention is untouched. At a reset, candidate coefficient means move to their field averages until evidence accrues; covariance remains unchanged. The eight-race cap means established participants also retain material shrinkage. This fixed design proved too conservative on these diagnostics; it was not tuned afterward.

Winner log loss is negative natural log probability of the actual winner. Top-pick accuracy uses the existing tie-fractional credit. Rank MAE is the mean absolute error of expected finish against F1DB display order, including nonfinishers, DNS and DSQ; it is not error on a sorted predicted finishing list.

Both stages have identical inclusion lists. Target results are used for the existing usability contract and scoring, never prediction features. Roster/result agreement creates retrospective selection bias. The final recorded field does not establish the roster known before the weekend. Snapshot revision publication is unverified historically. **These are retrospective roster replays, not true pre-weekend forecasts or certified as-of predictions.** Historical grids used in fitting belong only to prior races.

## Reproduction and verification

From `F1_Prediction_Engine`, use a new output name; files never overwrite:

```powershell
.\.venv\Scripts\python.exe -m f1engine.benchmark --from-year 2023 --to-year 2026 --seed 42 --samples 8192 --output outputs\my-stage-benchmark.json
.\.venv\Scripts\python.exe -m pytest -q
```

All **77 engine tests passed**, including team changes, rookies, pit-lane starters, regulation resets, bounded exposure, mean/covariance isolation, identical eligibility, deterministic replay and target/future-outcome independence. Synthetic cases exactly reproduce existing control and baseline probabilities. On real 2025–26 data, all **92 retained race-stage pairs** exactly match the previously saved control and baseline matrices. All **311 protected existing files** matched their pre-change hashes.

There is no prospective-superiority or significance claim. Any revised candidate needs a separately specified review; neither this candidate nor recent form is automatically promoted. The persistent pre-grid gap to recent form is the most useful review target, with existing defaults preserved.

Attribution: F1DB https://github.com/f1db/f1db, CC BY 4.0 https://creativecommons.org/licenses/by/4.0/. Outputs are derived/modified data. Archive SHA-256: `07ab1ff7725546e0dccb656f374ba4503ec27d66ed4d257d377866a240d993bc`.
