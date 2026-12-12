# Driver form for 2026 and paired race replay

This extends the standalone generator from e267dcc. Run it from F1_Prediction_Engine with the existing engine interpreter.

```powershell
python -m f1engine.driver_form --data-root <local-data-root> --cache <verified-cache> --out <new-empty-directory>
```

The generator verifies the local manifest, archive and cached database against F1DB v2026.23.0. F1DB is licensed under CC BY 4.0. The three JSON exports include source revision, URL and SHA-256 digests. Generated files and machine paths stay outside Git.

## Display data

Only Driver Intelligence opens driver-cards.json. The CSV is a human summary. Schema 2 retains the earlier event and summary fields. Each sample records n and race_ids. A count lists the races counted. Windows include the denominator and the complete entry span. Stable driver, constructor and race IDs identify the underlying records. The legacy eight-entry summary is retained for compatibility.

* The last five and ten starts include non-starts from the oldest included start through the last entry. If there are fewer starts, use all recorded entries. Positive laps or DNF establish a start unless an explicit non-start takes precedence. Unknown starts stay separate.
* The median uses all numeric classifications among starts, including classified retirees. Counts can overlap. Race points exclude sprints. F1DB leaves unawarded points null. All 23 races have the exact ten position/award pairs 25,18,15,12,10,8,6,4,2,1. Only a complete allocation supports treating a blank as unawarded. An incomplete allocation with missing points yields an unavailable rate.
* A stint spans contiguous rounds with the same constructor. Latest team means the last 2026 entry. The total includes earlier stints with that constructor. Lineups group identical sets of race entrants. Practice-only weekends require a practice result without a race entry. Announcement evidence is unavailable in this source. Neither a practice appearance nor a reported substitution establishes an event roster.
* Qualifying requires two distinct same-team entrants with numeric ranks. Positive gap means faster, calculated from the deepest shared positive segment as 200 times the difference divided by the sum. Race duels require both to start, two distinct numeric classifications and no retirement. Numbered-grid gains exclude non-starts, missing grids, pit lane and retirements.
* Mechanical and incident sets are conservative mappings of recorded labels. Other retirements remain unknown. NC without a reason stays unresolved. These labels imply no fault attribution.

The 506 entries cover 25 race drivers, 497 starts, 9 non-starts, 416 classifications and 89 retirements (59 mechanical, 27 incident, 3 unknown). Ten retirees were classified. Two statuses remain unresolved. There are 488 timed qualifying observations, 330 comparable race observations (165 pairs), 398 numbered-grid gains and 13 pit-lane rows. Twelve practice-only drivers contributed 42 driver/constructor weekends. Race entrants also had three practice-only weekends.

## As-of-race experiment

The offline replay shares the race record adapter with the generator. It never opens season cards. The input to each simulated distribution is a snapshot of strictly earlier results, with a retrospective target driver/constructor membership assumption. Target identities are sorted by driver ID. No grid, practice, qualifying, announcement or same-day results enter the features. The target result is scored before updating history. Historical warm-up starts in 2014 and skips the four unusable races 917, 1057, 1059 and 1094 under the existing eligibility rule. All 47 targets in 2025–26 are matched. This is a diagnostic on a retrospective release, with no fresh holdout or publication-time eligibility claim.

The baseline uses the engine's standalone recent rating with its season retention. The only variant adds 0.10 × (wins − losses) / (n + 8) for up to eight most recent clean same-constructor teammate race comparisons. The maximum magnitude is 0.05 rating units. A change of constructor clears the sample, including a return to a prior constructor. Missed rounds alone do not clear it. No coefficient was fitted. Both arms use 8,192 simulations per race with seed 42 plus race ID, identical driver ordering, temperature and random draws.

as-of-race.json records prior IDs, stint starts, evidence and offsets for each target. race-experiment.json contains per-race forecasts, labels, outcomes and aggregates. signal-coverage.csv splits coverage by driver and constructor. Of 986 target entries, 948 had evidence and 823 had nonzero offsets. Six debuts, 17 team resets and 15 entries without a clean comparison had no evidence. Another 125 had balanced records.

## Results

Each pair reads baseline → variant. Fewer than five previous starts defines a rookie. A transfer has at least five prior starts but fewer than five starts since changing constructor. Other entries are established. This definition uses observed starts since 2014, independent of later appearances.

| Group | Evidence / entries | Nonzero | Winner races | Winner log loss | Top-pick accuracy | Rank races | Rank MAE |
|---|---:|---:|---:|---:|---:|---:|---:|
| Full field | 948 / 986 | 823 | 47 | 1.8620 → 1.8493 | 29.79% → 27.66% | 47 | 3.6733 → 3.6840 |
| Established | 875 / 875 | 760 | 47 | 1.8160 → 1.8059 | 29.79% → 27.66% | 47 | 3.7045 → 3.7112 |
| Transfers | 49 / 79 | 43 | 16 | 1.3578 → 1.3672 | 43.75% → 37.50% | 25 | 2.8257 → 2.8448 |
| Rookies | 24 / 32 | 20 | 5 | 0.7265 → 0.7572 | 80% → 80% | 16 | 3.7932 → 3.7795 |

Only the full-field row scores the Grand Prix winner. Within each group, normalize the simulated win probabilities across group members and score the highest-finishing member when two or more are present. Rank MAE uses full-field expected positions against recorded result order, including retirements. Average absolute errors within race, then weight races equally. Group scores have different field sizes and cannot be compared across groups.

The variant modestly improved full-field log loss, picked one fewer winner and increased rank error. Transfer results worsened on all three metrics. Five rookie winner comparisons are too few to generalize. A same-team comparison does not isolate driver skill from strategy or car differences. Keep this experimental.

## Seat Change Timeline

Run the generator with `--cards-only` to refresh driver-cards.json in a new empty directory without running the diagnostic. The dated announcement ledger is [seat_changes.json](f1engine/seat_changes.json). It contains 18 records from 12 dated sources. Multiple records can share a source, and one notice can be visible on both drivers’ cards. A continuation keeps the originally displaced driver where the announcement identifies that seat. An unknown or unchanged predecessor is null. No explicit corrections were identified in these sources.

* Lawson’s opening row links the season announcement to the first observed race for context only. The next eight rows cover two constructors at Zandvoort, Monza, Madrid and Baku. Different weekends are separate notices.
* Hirakawa has FP1 assignments in Austria, Hungary, Mexico and Las Vegas. A separate Saturday announcement in Mexico covers FP3, qualifying and the race. The race column checks the start, not every intermediate session. Câmara has four race assignments from São Paulo to Abu Dhabi. The São Paulo notice identifies Ocon as the departing driver. Hirakawa was the previous weekend’s substitute.
* Race observations use the existing start rule. Practice observations require an exact F1DB race, driver, constructor and FP1 result. Las Vegas has no FP1 rows for any driver in v2026.23.0. The [Haas recap](https://www.haasf1team.com/news/las-vegas-grand-prix-practice-recap-1) independently reports one lap for Hirakawa. It is displayed separately and does not alter F1DB participation counts.

### Research lookup

```python
from datetime import datetime, timezone
from f1engine.seat_changes import as_of

notices = as_of(1168, datetime(2026, 10, 31, 14, 59, tzinfo=timezone.utc))
```

This returns only the earlier Mexico FP1 notice. A cutoff must be timezone-aware. The lookup reads only the announcement ledger. It returns partial assignments, never results, recaps or an eligibility list. Timestamps are the publication precision shown by the cited source. The complete minute or second must have elapsed. Exclude season-only context, unverified items, missing evidence and date-only items such as the November 4 Haas release. No publication clock is inferred from event dates.

Append a correction with a distinct id, supersedes pointing to its predecessor, and revision_published giving the independently supported revision time. Retain the original text and publication evidence. An eligible correction suppresses its predecessor only from that point forward. Unknown revision times cannot displace earlier evidence. This lookup has no forecast, Quick Estimate or benchmark caller.
