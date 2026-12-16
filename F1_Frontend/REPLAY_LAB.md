# Replay Lab

Replay Lab is a retrospective analysis workspace inside **F1 Intelligence → Advanced workspace → Replay Lab**. The standard view reads a saved stage benchmark without running the prediction engine or changing the archive. The optional stage comparison runs locally on demand.

This is a source feature; no archived probabilities, datasets, private profiles, or installer are bundled. Use the standard desktop setup, select **Advanced workspace → Replay Lab**, and open your local archived stage benchmark.

## Walkthrough

- The local archived 2023–2026 stage benchmark loads automatically if installed under the configured F1 data folder. Otherwise use **Open saved benchmark** to point to a stage benchmark JSON (schema v1).
- The 2026 Abu Dhabi race is selected by default when present. **Pre-grid** compares the archived engine control with recent form and hides starting assignments. **Post-grid** compares it with grid-only.
- **Lock forecast for review** writes a private receipt with the exact archive digest, shared entrant list, training cutoff, seeds, and forecast digests. No target results are written. **Reveal actual result** is available only after the receipt is written and verified; changing race, stage or archive relocks the view.
- **Season scorecard** explicitly scores a season of matched races. It shows winner-pick credit, winner log loss, mean finishing-rank error, observed top-five hit count, 95%-mass hit count, the average number of drivers in that list, and a chronological round-by-round breakdown. Ties at list boundaries are kept. The scorecard resets when stage, season, or archive changes.
- All archive rows share one ordered lineup per race. A missing stage, different probability matrix size, duplicate entrant or numbered grid, invalid probability mass, non-earlier training date, or mismatched actual roster is rejected. Archived metrics are rescored on reveal; a mismatch with the official archived scores withholds the comparison. The archive SHA-256 is a reproducibility record, not timestamp proof.
- This first version does not import telemetry, issue forecasts, read prospective logs, or certify historical source publication cutoffs. Do not treat a 95%-mass list as a calibrated guarantee.

## Create a local benchmark

Use the pinned F1DB setup before running this command from the engine folder with its Python environment:

```powershell
python -m f1engine.benchmark --data-root <local-data-folder> --from-year 2023 --to-year 2026 --output <new-local-benchmark.json>
```

Open the generated JSON in Replay Lab. The local benchmark remains separate from this repository. If you do not have a saved benchmark, the workspace will show a missing-data message rather than fabricate forecasts.

## Verification

With the project’s Python environment, run `python -B -m pytest -q tests/test_replay_lab.py` from F1_Frontend. Set `F1_TEST_DATA` to the local F1 data folder to run the real 2026 replay test. Windows screenshot and widget-flow verification is reproducible via `python -B -m tests.replay_lab_windows_smoke --data <F1 folder> --screenshots <output folder>` (or set PYTHONPATH to F1_Frontend and execute the script directly). It opens and closes a disposable desktop profile. It does not touch your regular app profile.

## Optional forecast stages for 2026

Choose **Advanced workspace → Replay Lab → Compare stages…**.
This opens a separate retrospective view that shows actual results immediately.
The archive review controls, Prediction Centre defaults and prospective entry
requirements stay unchanged. No benchmark JSON is needed for this comparison.

Select the matched season, all races including fallback, or one Grand Prix.
Double-click a race to compare the actual classification with expected finish,
win and podium probabilities. Compare the optional model with recent form to
isolate practice. Comparing it with the current engine measures both changes.
Lower winner log loss, Brier scores, ranked probability score and average
absolute rank error are better. Picks give fractional credit for ties.

Only this action starts the bundled local replay worker using Engine Python.
Supply verified F1DB v2026.23.0 via the configured data root or cache.
Choose a trusted, local 2026 OpenF1 SQLite import with matched weekends,
sessions, drivers and laps. The default lookup is OpenF1 2026 Import/openf1.db
under the project location. No practice file is included. The worker uses
read-only connections and returns computed comparisons in memory. No data
is sent to a service or saved in projects. Keep private inputs and results
outside Git.

The worker fits prior races from 2014 in date order. It sorts actual entrants
by driver ID, restricts grid information to the final stage and scores the
classification only after all predictions. Each method uses 8192 draws
with seed 42 + race ID. The baseline is the existing recent-form EWMA.
The optional method adds 0.15 times the median-centered, faster-positive
pace score scaled by 1.4826 times median absolute deviation and clipped to
±1.5. Missing drivers get zero adjustment. It uses the best positive,
fully sectored non-pit-out lap per matched entrant starting inside FP1 and
completed by 60 minutes before the first qualifying session, including
Sprint Qualifying. At least 16 entrants and 75% of the field must qualify.
Insufficient spread, coverage or unavailable practice triggers recent form.
The two season views separate actual FP1 coverage from the fallback policy.

This is an event-time diagnostic using retrospective lineups. It cannot
establish when individual records first became available. It does not
issue a live forecast or replace the separate 2027 eligibility workflow.

Choose the stage above the race selector. The first two stages use the
roster engine as the control. The final stage uses the grid engine. Pre-Q
means the optional recent form plus FP1 forecast. All stages retain recent
form if FP1 fails. Only the middle stage uses GP segment pace. Only the
last stage uses grid slots. See [2027 setup](FORECAST_STAGES.md).
