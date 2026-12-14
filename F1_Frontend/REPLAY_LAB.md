# Replay Lab

Replay Lab is a retrospective analysis workspace inside **F1 Intelligence → Advanced workspace → Replay Lab**. It reads a saved stage benchmark and never starts the prediction engine, downloads data, changes defaults, or writes to the benchmark being viewed.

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
