# Optional forecast stages

The normal Run forecast action stays on the current engine. Use Advanced
workspace → Prediction Centre → Optional stages… for a separate 2027 run.
Select the stage, then choose a local manifest. Save a new private report
outside the official log. Changing stages clears the previous view. This
workflow does not write to the official experiment or the main database.

## Inputs

Use the existing verified PRE_WEEKEND log under the project location in
`2027 Pre-grid Prospective/log`. Supply a local JSON manifest such as

```json
{
  "event_id": 99001,
  "schedule": "schedule.desc.json",
  "fp1": "practice.desc.json",
  "pace": "qualifying.desc.json",
  "final_grid": "grid.desc.json"
}
```

The ID is synthetic. Paths are relative to the manifest. Each points to
a **descriptor**. Only the selected stage input, schedule and practice
are read. Future paths can be omitted. Keep the exact files for every
revision locally and use new names for revisions.

Each descriptor has path, sha256, revision, source_url, published_at_utc,
received_at_utc and availability. The latter contains status verified,
reviewed_by, reviewed_at_utc, evidence_path and evidence_sha256. Resolve
paths relative to the descriptor. Evidence JSON must bind subject_sha256,
revision, source_url and published_at_utc and include publication_basis
and permission_basis. Use timezone-aware timestamps and SHA-256 of file
bytes. The operator must verify publication and session completion. File
hashes and local clocks cannot independently prove first availability.

* **Schedule** uses the verified event fields event_id, name, year,
  fp1_start_utc and race_start_utc plus fp1_session_key, fp1_end_utc,
  sprint (boolean), qualifying_start_utc and sprint_qualifying_start_utc
  (null on a normal weekend).
* **Practice** uses event_id, session_key, kind FREE_PRACTICE_1 and laps.
  Each lap uses driver, team, start_utc, lap_duration, sector_1, sector_2,
  sector_3 (seconds) and pit_out (boolean). Practice must be published
  after the session ends and reviewed before the first qualifying session
  minus one hour, including sprint weekends. The same deadline applies
  to the practice adjustment at later stages.
* **GP qualifying** uses event_id, kind QUALIFYING_RESULT and entries.
  Each entry has driver, team, position, q1_ms, q2_ms and q3_ms.
  Use positive integer milliseconds and null for missing segments or
  unclassified positions. Do not include Sprint Qualifying. Use a reviewed
  completed GP qualifying classification.
* **Final grid** uses event_id, kind FINAL_GRID and entries. Each has
  driver, team and grid (numbered slot). For a pit-lane start use null
  and grid_status set to pit_lane. Use the reviewed official final grid.

The field must match the first eligible pre-weekend run. A missing or
invalid parent, schedule, required GP classification or grid blocks the
stage. Practice missing, late or insufficient falls back to recent form
with any valid stage adjustment retained. A late pre-qualifying fallback
does not count as an on-time forecast. All runs stop at scheduled race start.

## Frozen calculations

The GP qualifying and grid weights were fitted separately to recent-form
residuals on 220 knockout races in 2015–25. Training used normalized
finishing rank, with zero for unknown grid and pit-lane slots. No 2026
refit. Pace uses the percent deficit to the fastest classified time per
GP segment, capped at 3 percentage points. Average the segment median
minus each deficit over available segments, neutral for missing drivers.
Multiply by 0.123105353250312. Grid uses 1 − 2 × (slot − 1) / (field size − 1)
times 0.17347366978379944. The grid stage omits qualifying pace. All
three modes use the existing FP1 adjustment and 8,192 draws with seed
42 + event ID. Keep all local inputs and exported reports out of Git.
