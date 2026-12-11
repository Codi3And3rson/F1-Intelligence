# F1 Prediction Engine 0.1.0

See [BENCHMARK.md](BENCHMARK.md) for the opt-in stage-aware benchmark. Run `python -m f1engine.benchmark` from this directory. The sparse-evidence candidate was not promoted; production defaults remain unchanged.
Runnable initial engine; standalone, offline after dependency installation. Python 3.11+ on Windows or Linux. This is the engineering package, not the theoretical research archive. No LLM required. The sibling `F1_Frontend` provides the desktop interface.

## Development ownership
Astra is the primary external development environment and coding agent for this project. It may maintain, test and extend the source code locally, but it is not part of the prediction software. Do not add an Astra wrapper, integration layer, runtime dependency or LLM requirement. The engine must remain independently executable. Dot handles data acquisition; ChatGPT provides mathematical research and independent review.

## Install on Windows
Extract the ZIP into `C:\Users\Andersons\Desktop\F1` so the new directory is `C:\Users\Andersons\Desktop\F1\F1_Prediction_Engine`. The existing `DATA` and `MANIFESTS` folders must remain siblings of the new engine directory. From PowerShell:

```powershell
cd "$HOME\Desktop\F1\F1_Prediction_Engine"
.\setup.cmd
.\.venv\Scripts\python.exe -m f1engine backtest
```

Setup installs NumPy, SciPy and pytest in an isolated local venv, runs tests, then verifies the selected data archive. Internet is needed only to install dependencies unless they are already available locally. If the F1 data root differs, put `--data-root "C:\path\to\F1"` **before** the subcommand. If multiple verified versions are present, select the exact manifest version using `--version v2026.23.0`. The engine does not modify or download source assets. Cached SQLite is extracted into `cache/`, and immutable JSON outputs are written to `outputs/`. These directories can be deleted and rebuilt. Avoid changing source files while reading them. Source registry metadata is trusted for licensing; the engine checks hashes, sizes and SQLite integrity, not legal eligibility or source independence.

## Commands
```powershell
.\.venv\Scripts\python.exe -m f1engine inspect
.\.venv\Scripts\python.exe -m f1engine backtest --from-year 2025 --to-year 2026 --stage grid
.\.venv\Scripts\python.exe -m f1engine backtest --from-year 2025 --to-year 2026 --stage roster
.\.venv\Scripts\python.exe -m f1engine --samples 50000 predict --request examples\forecast_request.json
```
Before using the final command replace the example placeholders with the entire actual entrant roster, F1DB driver/constructor IDs, and grid positions where known. The date is the forecast event date, not a claim that a race takes place on the sample date. Set stage `roster` for unknown grid, with null grids. The model excludes outcomes on or after that date. The engine assumes the supplied roster/grid were available at that cutoff; it cannot certify that. Unknown IDs are assigned prior ratings and flagged in output. Do not use an incomplete roster: probabilities are conditional on the supplied field. `--output` before subcommand writes a chosen new file (never overwrites). `--seed` controls simulation reproducibility. `--samples` bounds computational effort. JSON results are ready for a future standalone desktop UI or local API.

Requests must use an exact `YYYY-MM-DD` date, an explicit `grid` or `roster` stage, and 3â€“100 entrants with nonblank string driver/constructor IDs. Drivers and known grid positions must be unique. Grid-stage forecasts require each entrant to have either an official numbered slot or an explicit pit-lane assignment, for example `{"driver":"franco-colapinto","team":"alpine","grid":null,"grid_status":"pit_lane"}`. Keep official numbered gaps; do not renumber them or assign a numbered slot to a pit-lane entrant. Pit-lane entrants stay in the field with no numbered-grid adjustment and no invented pit-lane penalty; grid reports disclose this assumption. A null grid without `grid_status:"pit_lane"` remains unknown and requires roster stage, which ignores all grid features. Existing requests using only `driver`, `team` and `grid` remain supported. Both file requests and direct `forecast()` calls enforce these rules before filtering historical results. Compact dates and ISO week dates are rejected because their string ordering does not preserve the event cutoff.

## Data and rights
Uses only F1DB F1-SRC-008, release v2026.23.0 as tested. Attribution: F1DB https://github.com/f1db/f1db, CC BY 4.0 https://creativecommons.org/licenses/by/4.0/; model outputs are derived/modified. The included manifest states the license. Confirm current terms for your intended distribution. No FIA data, TUM, telemetry, weather or third-party source data is bundled or used by the predictor. No network acquisition or restricted data access. The extracted database is read-only for queries. F1DB is a retrospective release dated 2026-12-06; historical data availability and corrections have not been reconstructed. All historical evaluations are therefore explicitly retrospective, not independently certified as-of backtests. Actual starting-grid rosters are used, not a genuinely pre-weekend roster. The roster-only stage hides the grid feature but still conditions on the actual recorded field. In historical evaluation the usable-race check uses result/roster agreement; excluded events are logged, introducing potential selection bias. No tuning against the reported 2025â€“2026 scores was performed; the initial parameter values are manually chosen, not calibrated.

## Verification
`verification/` contains summary reports from actual execution on the supplied archive (2014â€“2026). Test commands above reproduce the methodology; floating point, timing and simulation differences may vary across platforms. The adaptive model improves grid-stage winner log loss over the tested grid baseline, but does not beat all metrics, and roster-only recent form is stronger. No claims of predictive superiority, deployment readiness or real-time calibration. The race-level bootstrap is exploratory and does not account for serial dependence. See ARCHITECTURE.md for engineering decisions and limits.

Windows verification on 2026-12-10 passed all 25 engine tests in the engine's local virtual environment (Python 3.14.4). Actual archive inspection found 275 races since 2014, with 271 usable. A 22-entrant roster forecast for 2026-12-06 trained only through 2026-11-29, and a grid-stage 2025 backtest evaluated 24 races; both CLI checks used 512 samples. `verification/windows-validation.json` records the environment and checks. These checks establish execution and cutoff behavior, not predictive quality.


## Calibration and locked evaluation
From the engine directory, run these commands with new output filenames (reports never overwrite):

```powershell
.\.venv\Scripts\python.exe -m f1engine --samples 8192 --output outputs\my-calibration.json calibrate --from-year 2018 --to-year 2022 --stage roster
.\.venv\Scripts\python.exe -m f1engine --samples 8192 --calibration outputs\my-calibration.json --output outputs\my-evaluation.json evaluate --from-year 2023 --to-year 2024
.\.venv\Scripts\python.exe -m f1engine --calibration outputs\my-calibration.json predict --request examples\forecast_request.json
```

Use `--stage grid` in a separate calibration run for grid forecasts. Requests using a saved calibration must match its stage and source and fall after its development years. The example forecast request must be replaced with your actual roster as described above. The desktop continues using default parameters; selecting calibration artifacts in the desktop is not implemented yet.

`calibrate` scores temperatures 0.15, 0.30, 0.50 and 0.80 by development mean winner log loss, using chronological predict-before-update backtests and identical seeds. Exact ties select the first candidate. It saves the chosen full configuration, candidate scores, stage, development interval, source hashes, simulation settings and an integrity digest. This digest detects accidental edits; it is not a security signature. Baseline temperatures stay fixed at the original default. Only temperature is tuned; the remaining rating parameters are unchanged. Candidate boundaries should not be expanded in response to held-out scores without reserving another evaluation interval.

`evaluate` rejects overlapping development/evaluation years and changed sources. Hyperparameters remain locked; after scoring each race, its outcome updates ratings for the next race. Reports contain proper scores, annual summaries, exploratory paired race-bootstrap intervals and ten-bin entrant-level win reliability diagrams as numerical tables (including counts and expected calibration error). Entrant predictions within a race are dependent; bins are descriptive, not independent confidence estimates. Repeated use of evaluation scores for tuning turns that interval into development data. Source release corrections and historical roster availability remain unverified, so this is retrospective evaluation, not a prospective trial.

Verification on 2026-12-10: **48 engine tests** and **57 frontend engine-integration/report-validation tests** passed. Both stages selected temperature 0.15 from 101 development races (2018–2022), then evaluated 45 races (2023–2024) at 8,192 samples and seed 42. Grid winner log loss was 1.2757 versus recent form 1.5145 and grid baseline 1.9194; roster winner log loss was 1.5743 versus recent form 1.5145 (lower is better). Roster performance still needs work. Calibration artifacts and evaluation summaries are in `verification/`; full per-race reports are in local `outputs/`. These results do not establish universally calibrated probabilities or superiority.

Multi-year advances now apply each intervening annual/regulation retention step to ratings, covariance, recent form and retirement counts. Configuration values must be finite with valid variance, temperature and retention ranges; seeds must be nonnegative integers and samples integers from 100 to 1,000,000. Direct backtests reject unknown stages and invalid year intervals; histories must be chronological with matching canonical dates and season years. When direct callers supply both request entries and a separate entrant sequence, they must agree.
