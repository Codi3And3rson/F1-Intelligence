# Architecture

- `main.py`: QApplication startup, local settings and single-instance QLockFile.
- `app/core/state.py`: dependency-free settings validation, atomic JSON, project schema, roster checks.
- `app/core/window.py`: window, navigation, docks, project/session lifecycle, QProcess task dispatch.
- `app/services/engine.py`: exact existing engine CLI contract, interpreter selection and report invariants.
- `app/services/history_worker.py`: uses the existing engine source verification, queries SQLite in read-only mode, and attaches optional local event metadata. Does not import acquired repositories.
- `app/services/event_metadata.py`: exact event joins for supplier nominations and session coverage, plus archive-wide availability. Verifies the nominated tyre file against its unique local receipt; hashes inventory files without treating inventories as verified payload coverage. Missing/corrupt optional references produce diagnostics and do not prevent base history loading.
- `app/components/event_details.py`: selected-event tyre and session panels, archive-wide evidence/gaps, and source records. Selection changes and model resets clear old event details.
- `app/services/windows.py`: explicit current-user registration for startup and Open With.
- `app/components/pagination.py`: read-only table model, full-result numeric/text sorting and bounded page views. Historical filters operate before sorting and paging; selection resolves through the model to the correct race.
- `app/services/report_store.py`: validated portable snapshots of complete forecast/backtest payloads and local restored report copies. Saved metadata paths are inert.
- `app/workspaces/`: overview, forecast, backtest, historical data and capability placeholders; settings UI.
- `app/components/distribution.py`: complete rank probability matrix with a fixed color scale, precise tooltips and explicit small nonzero values. Forecast summary, chart and provenance use separate tabs to preserve table space.
- `app/themes/`: QSS and palette application.
- `tests/`: pure core tests, optional real integration test, GUI smoke tests.

## Process contract

The frontend calls the sibling engine's configured Python via QProcess (program and argument list, no shell). `inspect` emits JSON stdout; `predict` and `backtest` write to a unique explicitly requested report path. `history_worker.py` emits JSON stdout using the existing verified source adapter. All jobs are asynchronous relative to the UI. One active job at a time. Exit, project replacement/recovery, and engine/data setting changes are prevented while a job is running; appearance settings remain available. Cancellation kills the child and ignores partial reports. Process callbacks are tied to the originating job. UI validates finite scalar values, forecast matrix normalization and consistency, display metadata, and report structure before rendering. Request paths, reports and logs belong to the frontend profile. Engine's verified SQLite cache belongs to engine directory. No writes to acquisition manifests or data.

## Development constraints

Keep Python engine independent, no Astra runtime imports. Preserve provenance and validation-scope fields. Never substitute missing capabilities with invented values. Future work: typed task contracts and capability negotiation, progress events, memory/CPU sampling, database-level history streaming and persisted history filters, telemetry data adapters, physical simulator, theme accessibility, install packaging, registry uninstall and remaining Windows acceptance checks.

## Saved report lifecycle

Schema 1 projects remain compatible: an optional `reports` object embeds the latest forecast and backtest. Saves validate completed report files before atomically replacing a project; unreadable or damaged report files abort the save. Recovery snapshots use the same format. Successfully completed forecasts/backtests mark project content dirty; loading saved project reports does not. Session reports newer than the project (or from an unnamed session) remain unsaved changes, so switching projects still offers to save them.

Session JSON independently embeds the latest reports, so Previous session can restore results completed after the last project save. Explicit project opens ignore unrelated session reports. An absent legacy session reports field keeps project reports; an empty reports object intentionally clears them. Invalid session reports fall back to intact project reports where available and are logged. Discard on exit omits the session report overlay, leaving the saved project authoritative. Unnamed sessions may restore a validated forecast request. Backtest input controls restore valid report years/stage. Closed tabs remain closed.

Restoration revalidates each embedded payload, writes it under a new profile-local `restored/<uuid>/` directory, and uses the normal display/export path. Full metadata, validation scope and source attribution survive unchanged. A damaged report does not block a valid sibling. Existing report archives in old run folders are not automatically imported. Restored copies are not currently pruned automatically. No acquired source assets are modified.

## Historical reference metadata

The six-column race model remains unchanged. Optional `event_metadata` travels only with the history report; it never enters forecast requests or model features. Nomination joins require exact F1DB race ID, season, round and circuit (and date if supplied by the reference). The current supplier reference has no event date, so the joined race date is explicitly distinguished from source data. Session coverage requires exact ID/year/round/date/circuit/layout. Duplicate event/session matches are rejected.

Tyre publication is compared at date level in UTC; this is not forecast-cutoff certification. Zero and unknown counts remain distinct. OpenF1 index status does not imply downloaded telemetry, FIA saved counts remain distinct from indexed files, and archive-wide availability is never presented as event-specific coverage. The source tab retains SHA256, receipt/paths, attribution, permitted-use notes and diagnostics. Source URLs and paths are displayed as reference text; no remote retrieval or payload opening occurs. Existing history reports without optional metadata remain compatible.
