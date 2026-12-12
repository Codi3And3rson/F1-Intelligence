# F1 Intelligence — desktop research frontend v0.1.0

Professional Python/PySide6 Qt Widgets desktop shell for the standalone F1 Prediction Engine v0.1.0. Astra is the external lead developer, not a runtime dependency. No LLM, web server or network is required for normal execution after dependency installation. No acquisition files are included or modified.

## Install on Windows

This is the source setup. The optional PowerShell installer below is for existing development environments; it is not a distributable installer. See [Windows preview readiness](../docs/windows-preview.md).

From the cloned repository, keep the frontend and engine directories as siblings. Set up the engine first and follow the [pinned data guide](../docs/data-setup.md) for history and forecasts.

```powershell
Set-Location F1_Frontend
.\setup.cmd
.\launch.cmd
```

Python 3.11+ required. Initial pip installation requires dependency access. In System Configuration, configure Data root, standalone engine directory, and optional Python executable. By default the frontend uses the engine's own virtual environment. If multiple verified F1DB releases are present, choose the release version explicitly. Inspect database, then open Historical Explorer and load data. Select a historical event to populate a retrospective forecast request, or supply your own verified entrant IDs and date. For pre-grid forecasts use roster stage. For post-grid forecasts supply unique numbered slots or explicit Pit lane (PL) assignments for every entrant. Historical Explorer preserves official slots and gaps. Pit-lane entrants remain in the field and receive no numbered-grid adjustment; unknown positions require roster stage, which ignores all grid assignments. The engine is uncalibrated; do not treat its outputs as certified forecasts. See engine limitations in each forecast.

## What is included

In Historical Explorer, select a race with a recorded grid and choose **Create forecast**. Prediction Centre checks the request as you edit it. Completed forecasts open on **Summary**, with **Edit request** available above the report. **Win probabilities** ranks drivers by win chance, and **Source and limitations** includes a **Show source JSON** option. With the default dock layout, active jobs show elapsed time and a Cancel button in the status bar. Use **View** to open the activity log or Task manager.

12 navigable workspaces; tab order and docking/geometry persistence; detachable navigation/activity/task docks; menus and toolbar; read-only source browsing; forecast and backtest jobs through QProcess, cancellation, logs, JSON export, project drafts and recovery snapshots. Driver/constructor/circuit pages display historical source records, not advanced analytical models. Telemetry, strategy, weather pages are explicitly unavailable placeholders. Forecast results have separate summary, full position-probability matrix, win-chart, and source/limitations tabs. The matrix retains exact probabilities in tooltips and marks nonzero values below 0.1%; rows and columns sum to 100% before display rounding. JSON export preserves the original engine report. Historical Explorer and the driver, constructor and circuit pages offer First/Previous/Next/Last controls, page counts and exact displayed ranges. Select a Historical Explorer event to view tyre nominations, publication/source details and per-session local data availability. Separate Archive availability and Sources tabs show broad coverage, gaps, provenance and loading diagnostics. The current local reference joins 23 tyre nominations and 980 session records across 196 held race weekends, plus 11 archive-wide data categories. No fake data is shown.

Settings: startup registration (opt-in HKCU Run, Windows), Home/Blank/Previous session, reopen saved project and tabs, tray/close behavior, single-instance lock (next launch; second instance rejected rather than forwarding), project directory/format, recent history, confirmations for forecasts, unsaved changes warning, autosave snapshot (not overwrite), .f1project Open With registration (Windows user chooses default), dark/light/system/custom palettes, accent, fonts, scaling, density, toolbar icon size and native/text-only style, fade animation, window opacity, theme import/export. Custom title bars and background blur/effects are deferred and disabled. Scaling applies font and heading sizing, not full native DPI geometry. Native multi-monitor docking relies on Qt. Project format is JSON under .f1project or .json; reports export as JSON. Projects and recovery snapshots embed the latest completed forecast and backtest, including complete probabilities and provenance. Reopening a project restores those reports without rerunning the engine, even in a different profile. Previous session also restores reports completed since the last project save while preserving closed tabs. Reports newer than the saved project remain marked as unsaved until saved into that project. Home/Blank startup and disabled session restoration do not load session reports. Explicitly opening a project uses its own reports. Choosing Discard on exit does not restore discarded reports on the next launch; manual autosave recovery remains available. Invalid saved reports are skipped with an Activity log explanation, while valid reports remain usable. Autosave keeps one recovery snapshot per profile; use File > Recover autosave. Settings/session files are in Qt AppLocalDataLocation (or `--state-dir` override), not in acquisition folders. Multi-instance mode shares profile files unless separate `--state-dir` is supplied. Registry changes occur only on explicit apply/registration. Remove startup via settings before moving installation; choose file defaults in Windows.

## Compare a saved forecast with local results

Open a project and choose **Prediction Centre > Comparison**. If the request
editor is open, choose **View report** first. The tab reads the completed
report, independent of draft edits. It uses loaded Historical Explorer data
or opens the matching SQLite cache read-only under the configured engine
directory. **Load local history** refreshes the historical data. Comparing
and reopening projects never run a prediction.

Historical Explorer carries the event ID from the selected race into new
requests. Changing the draft date clears this ID. Actual results stay out of
requests, projects' draft fields and exported forecast reports. For older
reports without an ID, the tab requires a matching saved database SHA-256
and exactly one race on the saved date. It labels this fallback. Explicit
event IDs must match the local date and never fall back to another race.

The comparison joins by event and driver IDs and checks constructors and
the complete field. Missing results, conflicting identities, duplicates or
invalid display order replace the score with an explanation. Mean absolute
error uses the unrounded expected finish and F1DB display order across all
entrants, including DNS and DNF. The Result column retains the source status.
The initial order follows expected finish. Click column headers to sort.

For the two read-only project tests set F1_TEST_REPLAYS to the directory
containing 2026 Abu Dhabi GP and 2025 British GP and F1_TEST_ENGINE to the
existing engine directory with its populated cache. Run
`python -m pytest tests/test_comparison.py` with the frontend interpreter.

## Verification and limitations

Windows verification on 2026-12-10 passed 173 frontend tests with no skips, including historical pagination, portable project/session report restoration, Qt workspaces, asynchronous task failure/cancellation/restart, session recovery, report validation, and real-data CLI and QProcess integration. The actual archive contains 275 modern races and 1,172 historical races; the integration checks use a 22-entrant forecast and 24-race 2025 backtest at 512 samples. Desktop forecast results match a standalone engine invocation exactly, and exported JSON matches the original report. Native Windows launch, restored forecast/backtest display, and navigation to the last page of 27,797 historical result rows were exercised in an isolated temporary profile. The sibling engine passes 25 tests and now rejects noncanonical cutoff dates and incomplete grid-stage requests. See `verification/` for evidence.

Windows startup/tray/file associations, the full theme matrix, high-DPI/multi-monitor behavior, and packaging remain unverified. No Windows executable is shipped. Run the remaining checklist in DEVELOPMENT.md before distribution. CPU/RAM monitoring, determinate task progress, advanced telemetry/strategy/environment models, custom title bar, background effects and independent workspace detachment beyond dock panels are not implemented. Historical tables page through all matching rows with 50, 100, 250 or 500 rows per page. Search and column sorting apply to the entire matching result set before pagination. The full verified historical dataset is loaded into memory; database-level streaming is not implemented. Added tyre and coverage information is retrospective reference metadata only; it is not used by the prediction engine. A tyre nomination is not observed stint usage or degradation. Blank counts remain unknown, and an indexed session is not a verified telemetry payload. No predictive performance claims are made by the frontend.

Qt/PySide6 and dependencies have their own distribution licensing obligations. Review before distributing binaries commercially.

## Local Windows installation

Use the existing Python environments and shared verified engine cache. Prepare an untracked JSON file outside the checkout with absolute paths for `pythonw` (frontend), `engine_python`, `cache`, `data`, `replays` and a fresh `profile` directory. Optional keys `server`, `model` and `evidence` point to the local Vulkan llama-server executable, Qwen GGUF and prospective folder.

Run `./install.ps1 -Configuration <file> -Preview` from this directory to list files and sizes. Omit `-Preview` to install tracked runtime sources from the current checkout under LocalAppData/Programs and create the F1 Intelligence desktop shortcut. Existing installs and shortcuts are refused. Keep the shared environments and data available. The installation uses its own local.json and creates settings only on first launch.

### Ask F1 home

Normal launch opens Ask F1. Explicit project launches open the workspace. **Open Advanced Workspace** keeps the editor, reports, history, driver cards, Seat Change Timeline and other pages in this window. Return with the **Ask F1** toolbar button or Ctrl+Shift+A. Ctrl+Shift+N creates a chat, Ctrl+L focuses the question, Enter sends and Esc closes the evidence drawer. The profile stores up to 25 conversations in `local-chats.json`. Starter buttons fill an editable question.

**Try a demo** checks a Silverstone claim against the verified F1DB v2026.23.0 cache. If the cache cannot be verified, the button shows a labeled, attributed three-value sample instead; it offers no replay or forecast. Open Grid or Race to read the underlying rows. Choose **How close was our prediction?** to load a retrospective roster replay and **Compare with actual** to inspect the same race in Prediction Centre. The comparison is temporary and does not replace project data. The demo does not run a forecast or require Qwen.

Set `F1_ENGINE_CACHE` to the existing engine cache or use the configured engine's cache directory. Set Project location to the directory containing the race replay folders. The lookup requires one matching roster-only forecast JSON ending in `forecast.json` inside a direct event subdirectory. It validates source, date, stage, roster and probability distributions and checks the file digest again at comparison time. Set the driver form path to the 2026 Seat Timeline export for FP1 notices and team recaps. Questions use explicit years and circuit names, GP identifiers or rounds. Try “Who won Silverstone in 2025?”, “What about qualifying?” or “Did Hirakawa race at Las Vegas in 2026?” Missing session rows alone never establish a negative claim.

The existing forecast worker handles upcoming races. The desktop launcher leaves Qwen off until needed and stops its server on exit. Try “Who wins the opener, then find out who’s most likely to podium in round two?” Supply the year if prompted. After the first result, choose **Next** to check round two. Each missing forecast needs its own estimate approval. A new season clears the previous race and queued action.

## Optional local model in a source checkout

With the model off, supported lookups and estimate confirmations use the local data adapters. To enable Qwen, start a local llama.cpp server on IPv4 loopback only and verify its loaded model.

- Set `F1_ASK_PORT` to the local server's port. The client accepts only a port, uses no proxy and follows no redirects.
- Set `F1_ASK_EVIDENCE` to the local prospective evidence directory containing `Dot-Source-Intake`, the public-source research note and `log`. Configure the usual data root and standalone engine Python in System Configuration. Use a separate `--state-dir` for the prototype.

Ask “Who wins the first race of the 2027 season?” The panel tracks the season, active race and metric separately from the transcript for this session. It resolves race names and rounds from the verified calendar, checks the reviewed event mapping and reads the first eligible saved pre-weekend engine forecast by completion time. It ignores projects, scored replays, excluded records and other stages. Without a match, click the race-specific button (for example, **Quick Estimate · Bahrain**) or type “Use what we have now.” The worker rechecks the pending event before calculating.

Ask “What about the podium?” to see the highest chances of finishing in the top three. The panel reuses the current estimate and sums each driver's probabilities for positions one through three. A winner-only report cannot answer a podium question. Ask “What about round two?” to carry the metric to a new race. Switching clears the old offer and estimate immediately. Unresolved switches leave the button disabled until you identify a race.

Quick Estimates use the existing recent-form baseline, 8,192 samples, seed 42 plus the verified event ID (42 if unavailable), and verified F1DB history through the reviewed release before the race. The parser requires the local announcement's declared seat count, two drivers per team and unique matches to historical drivers. A missing or unmatched lineup yields a historical driver ranking only. The season field is an assumption. These exploratory estimates are uncalibrated.

Qwen translates a single question and can select an explanation from app-supplied sentences. The worker validates the action, season and explicit consent. It never executes model text. The worker writes separate `quick-estimates` JSON in the profile. These records have no scoring path. In source mode the server is externally managed.

Run `python -m pytest tests/test_ask.py` for offline checks. The optional two-turn Qt integration uses a stub HTTP router and real evidence when `F1_TEST_ASK_EVIDENCE`, `F1_TEST_DATA`, `F1_TEST_ENGINE` and the usual `F1_TEST_PYTHON` are configured.

## Historical form for 2026

In System Configuration under Driver Intelligence, choose the local
`driver-cards.json` from the standalone 2026 driver form generator and apply
settings. Open Driver Intelligence → 2026 Form. Reload reads a refreshed export.
Historical records remain available independently. The optional file path stays
in local settings. Projects and prediction requests contain no card data.

The view expects F1DB v2026.23.0. Round ranges cover consecutive race entries,
including non-starts. Schema 2 shows the last five and ten starts, team
stints, lineups, reliability and all weekend rows. Legacy cards retain
the eight-entry view. See [generator and replay notes](../F1_Prediction_Engine/DRIVER_FORM.md)
for point allocations, samples and exclusions. Qualifying duels
count classified comparisons, while the median gap uses timed pairs. A positive
gap means the selected driver was faster. Practice-only drivers are grouped by
driver ID with weekend counts for each constructor. Set `F1_TEST_FORM` to the
local JSON path to include the pinned export in frontend tests.

In Teams and seats, select a Seat Change Timeline row to see its publication
evidence and open the original announcement. Stints and lineups remains
available next to the timeline. The dated team recap for Las Vegas is
separate from the pinned results. Older exports retain their lineup view.
