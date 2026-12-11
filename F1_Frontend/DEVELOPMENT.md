# Astra development handover

Build checkpoint, 2026-12-10: both virtual environments are installed. All 173 frontend tests pass with actual-data tests enabled, and all 25 engine tests pass. Native Windows launch, forecast summary, full position matrix and chart were checked using a temporary profile. Completed work includes canonical cutoff validation, full forecast distribution UI, strict report validation, full historical pagination, portable project/session report restoration, cancellation/restart protection, safe recovery during jobs, and exact restoration of closed tabs. Evidence is in `verification/frontend-tests.xml` and `verification/windows-validation.json` (engine evidence lives in the sibling engine's verification directory).

Pagination, saved report restoration, and Historical Explorer reference metadata are implemented. The complete actual-data desktop workflow was rerun before adding metadata and after the final table/panel changes; see `verification/desktop-workflow-before-metadata.xml` and `verification/desktop-workflow-after-metadata.xml`. All four history pages use a table model with global sorting/filtering and selectable page size. Projects, recovery snapshots and Previous session restore completed reports and preserve export data. Next priorities: preserve historical filters/page selection across sessions, consider streaming history queries for larger datasets, and finish Windows acceptance checks below before installer packaging. Telemetry, weather and physical strategy models remain explicit placeholders and need separate data/model work.

Manual acceptance checklist:
1. Start with configured engine, inspect actual database, load history, filter driver/constructor/circuit pages; inspect source registry. Verify nothing in DATA or MANIFESTS changes.
2. Select historical event, run forecast, compare JSON with standalone engine using same date/roster/seed/samples; export. Check position distribution normalization. Run a one-year backtest and compare reports.
3. Cancel running job; verify UI stays responsive, partial result is ignored and next task can start. Check missing-engine/invalid request and missing data errors.
4. Open all tabs, reorder, close/reopen, float docks, move to second monitor, restart with Previous session. Verify layout and saved project restoration.
5. Save/Open .f1project and JSON; edit draft, check unsaved prompts, autosave recovery, recent history limit. Verify no original project overwrite by autosave.
6. Exercise light/dark/system/custom, font scaling, density, icon size/style, opacity, palette import/export, animations, fullscreen.
7. Test tray restore/exit, close behavior, single-instance rejection, startup behavior and explicit Windows registry changes on a test account. Verify startup toggles remove own Run entry and file association does not override Windows UserChoice.
8. Test 1080p/1440p/high-DPI and multi-monitor. Fix layout/accessibility regressions before shipping. Theme blur/custom title bar explicitly deferred.

Run the complete frontend suite from its directory:

```powershell
$env:F1_TEST_DATA = (Resolve-Path '..').Path
$env:F1_TEST_ENGINE = (Resolve-Path '..\F1_Prediction_Engine').Path
$env:F1_TEST_PYTHON = Join-Path $env:F1_TEST_ENGINE '.venv\Scripts\python.exe'
.\.venv\Scripts\python.exe -m pytest -q -s --junitxml=verification\frontend-tests.xml
```

Without the environment variables, the two actual-data integration tests are skipped. `test_live_engine.py` exercises the CLI adapter; `test_live_gui.py` exercises inspect/history/forecast/export/backtest through the real QProcess window and compares forecast results with the standalone CLI. It also reopens a saved project in a fresh profile and restores a previous session after deleting the original run reports, checking exact forecast/backtest payloads and re-export. The Qt tests use the offscreen platform; native desktop checks are additional, not implied by their passing. The live desktop test now exercises sorting/paging before event selection, validates 23 nominations and 196 covered events, renders metadata, and repeats forecast/export/backtest/project/session restoration checks. Optional metadata tests cover receipt hash failures, mismatched/duplicate joins, missing inventories, null/zero counts and selection reset behavior. Keep F1-001 source read-only and record actual measurements. The statistical model is unchanged; engine request validation was hardened.
