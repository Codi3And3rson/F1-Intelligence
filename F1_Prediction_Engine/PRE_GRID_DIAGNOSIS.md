# Why pre-grid loses to recent form

The dominant diagnostic weakness is the fitted pre-grid performance signal across established drivers. Rookies and transfers expose some optimism, but they are not the main source of the loss. The 2026 reset makes the opening forecast less decisive; simply weakening that reset does not fix the season. Defaults and all production files are unchanged.

This analysis reuses the benchmark's exact **46 matched 2025–26 races**, including its exclusion of Spain 2025's duplicate numbered grid slot. It also retains the same earlier 45-race comparison in the machine-readable file, without adding races. Source: pinned local F1DB v2026.23.0. Seed: 42 + race ID; 8,192 samples. Every replayed control/recent probability matrix exactly matches the saved benchmark. All cohorts and prediction inputs use only earlier modeled history. Actual winners and finishes enter scoring afterward.

These are previously reviewed diagnostics and retrospective actual-roster replays, not a fresh holdout or true pre-weekend forecasts. Cohort comparisons and mechanism swaps below do not establish causal attribution or statistical significance.

## 1. The main gap is the mean signal, with uncertainty a smaller contributor

| Pre-grid diagnostic | Winner log loss | Top-pick accuracy | Rank MAE |
|---|---:|---:|---:|
| Current control | 2.2325 | 28.26% | 4.2071 |
| Control means, latent covariance set to zero | 2.1648 | 30.43% | 4.0990 |
| Recent-form means with control covariance | 1.9348 | 30.43% | 3.7306 |
| Existing recent form | 1.8646 | 30.43% | 3.6688 |

Zero covariance removes only Gaussian rating uncertainty; the same Gumbel ranking noise and temperature remain. These are explanatory swaps on the same fitted histories, not tuned replacement models.

Using the symmetric average of the two swap orders, the **0.3680 log-loss gap** partitions into **0.2990 (81%) from the mean signal** and **0.0689 (19%) from latent covariance**. The **0.5383 rank-MAE gap** partitions into 0.4533 and 0.0850 respectively. The pieces sum exactly to the observed gap, but this is accounting within this chosen two-factor experiment, not real-world causal proof.

The control's average cross-driver score standard deviation is **0.273**, versus **0.399** for recent form. Its win distribution is more diffuse (mean entropy 2.703 versus 2.309), and it assigns the eventual winner an average **11.80%** probability versus **17.50%**. Top-pick accuracy differs by only one correct pick out of 46; probability strength and ranking quality explain much more than the identity of the top pick alone.

The code provides a plausible mechanism: the engine estimates regularized driver and constructor effects while also fitting historical grid position. Hiding the target grid does not undo the earlier division of performance among those effects. Recent form instead tracks the combined realized driver/car finishing performance with a 25% update weight. The engine's weaker mean signal is measured; whether historical-grid adjustment, factor separation, response speed or another modeling choice causes most of that weakness is not isolated by this analysis. A dedicated stage-specific fitting test would be needed.

For example, the saved Australia 2025 replay assigns winner Lando Norris 4.90% versus recent form's 13.02%; at Monaco 2026 it assigns winner Kimi Antonelli 14.39% versus 30.08%. These selected examples illustrate the measured gap, not independent validation.

## 2. Rookies: important uncertainty, little of the aggregate rank gap

Groups are disjoint and defined using prior usable modeled appearances since 2014, not official rookie eligibility. A modeled appearance can include DNS. The first two groups take priority over transfer status.

| Prior-information group | Entrant/race rows | Control rank MAE | Recent rank MAE | Contribution to total rank-MAE gap |
|---|---:|---:|---:|---:|
| No prior modeled appearance | 6 | 5.640 | 5.640 | -0.0002 |
| One to four prior appearances | 25 | 3.093 | 2.876 | +0.0062 |
| First five appearances after a constructor change, with at least five prior appearances | 75 | 3.955 | 3.687 | +0.0199 |
| All other established entries | 860 | 4.251 | 3.672 | +0.5124 |

The group MAEs are entrant averages. Contributions use each entrant's error difference divided by that race's field size, then average across the 46 races; this preserves the benchmark's equal race weighting. That explains the tiny difference in sign for the near-equal zero-history group. Contributions sum to +0.5383.

New-history drivers begin with a neutral driver mean and driver prior variance 0.20; the engine also includes their constructor estimate and covariance. Recent form begins with a neutral score but no Gaussian latent uncertainty. The engine's uncertainty creates more upper-tail winning chances: over the 31 early-history rows it allocates **1.365 expected wins**, versus **0.589** for recent form. There were **zero actual wins** in these rows. This is descriptive over-allocation in a tiny selected sample, not proof that rookie win probability should be zero.

The combined early-history contribution to the total rank-MAE gap is only about **1.1%**. Debut rank errors are essentially tied; the engine loses slightly after one to four observations. Broadly suppressing rookie estimates therefore cannot explain or fix the overall deficit.

## 3. Team changes: optimism exists, but effects vary by driver

The control has no explicit team-change reset: a driver retains the learned driver component and combines it with the new constructor component. Recent form also carries past-team results, so it is not automatically transfer-aware either. Its larger update weight can adapt the combined score after new outcomes arrive. Constructor IDs define these transitions; renames and reorganizations may also count as changes, so the group is not a clean causal set of driver moves.

Across 75 early-transfer rows, the control predicts finish about **0.92 places better than actual**, versus **0.24 places better** for recent form. It allocates **2.581 expected wins**, versus **1.381**, with no observed wins in those early-transfer windows. Its rank-MAE disadvantage is 0.268 places within the group, contributing only **3.7%** of the overall gap.

Effects are mixed. Over the first five qualifying transfer appearances, Hamilton's rank MAE is 5.920 versus 4.753 for recent form; Sainz's is 5.070 versus 6.241, favoring the control. Tsunoda also favors the control across his ten selected transfer-window rows. These small samples do not justify a universal team-change penalty.

All 46 winners occur in the established group under these definitions. An exact probability partition attributes **0.0593** of the 0.3680 log-loss gap to assigning less total mass to that group, and **0.3087** to worse winner probabilities *within* it. Even the probability leaked toward early-history/transfer entries explains only about 16% of the log-loss difference. Do not assign race-level winner log loss to rookies merely because they were present in the field.

Established entries account for **95.2% of the rank-MAE gap**. Norris, Verstappen and Piastri are its three largest established-driver contributors; the issue is broader than sparse history.

## 4. The 2026 reset increases uncertainty, but is not the main repair

Both methods already retain only **35%** of prior scores at the 2026 boundary, versus **85%** at an ordinary season boundary. The engine additionally restores rating variance toward its priors. It does not merely erase the means.

At Australia 2026, compared with an isolated branch using ordinary 85% retention only at the 2026 transition, the default reset reduces the control score SD from **0.206 to 0.085** and increases average latent variance from **0.315 to 0.514**. Recent form's SD falls from 0.343 to 0.141, but it has no additional Gaussian uncertainty. This makes the engine especially diffuse at the opening race.

| 2026 interval | Control log loss | Recent log loss | Control rank MAE | Recent rank MAE |
|---|---:|---:|---:|---:|
| First five rounds | 2.2501 | 1.9794 | 5.0095 | 4.5176 |
| Remaining 18 rounds | 2.3159 | 2.0016 | 3.9806 | 3.3384 |

The gap persists after the opening five rounds; rank-MAE disadvantage grows from 0.4920 to 0.6422. It is not just a cold-start effect.

The isolated ordinary-retention control branch gives **2.2904** early log loss, worse than the default's **2.2501**. Across all 23 races it gives **2.3059 versus 2.3016** log loss, **4.2122 versus 4.2043** rank MAE, and identical 26.09% top-pick accuracy. Thus this diagnostic does not support weakening the reset. The branch copied the control immediately before 2026, changed only that transition, restored the normal config before fitting, and continued predict-before-update. No 2017 or 2022 boundary was changed.

The recent-form ordinary-retention branch slightly improves 2026 log loss (1.9785 versus 1.9967) but lowers top-pick accuracy (26.09% versus 30.43%). This further argues against treating any single reset adjustment as an established improvement.

## 5. Why the previous shrinkage candidate made things worse

The control already has too little cross-driver mean separation relative to recent form on these diagnostics. The candidate shrinks that signal again while preserving the same covariance and temperature. Its eight-race exposure cap and four-race prior imply that even eight uninterrupted recent appearances retain only about **54%** of the deviation from the field average. It is therefore substantial shrinkage even for established entries, not solely a sparse-history safeguard. At the 2026 boundary it temporarily removes all mean differences while retaining uncertainty.

The result is consistent with the earlier deterioration to log loss 2.5433 and rank MAE 4.5540. No candidate parameters were adjusted after seeing these results.

## Evidence and next review

Saved files:

- `verification/pre-grid-diagnosis.json`: replay checks, cohort counts, scores, swap decomposition, reset branch and selected race examples.
- `verification/pre-grid-diagnosis-entrants.csv`: prior-history labels, actual constructor, fitted components, expected ranks and win probabilities for each retained entrant.
- `verification/pre-grid-diagnosis-attribution.json`: exact winner-mass partition and per-driver transfer comparisons.
- `verification/diagnose_pre_grid.py`: offline analysis implementation. It writes new files exclusively and refuses to overwrite prior reports.

All 91 original matched replays reproduced the control and recent matrices exactly (182 comparisons); focus remains the same 46 diagnostic races. Source provenance was matched to the benchmark and existing source/application/forecast/baseline hashes were checked before and after. No timing, weather or new external data was used. Default configs and predictor/frontend code were not edited.

The most useful separate review is **pre-grid mean estimation**, including whether fitting without historical grid adjustment better captures combined driver/car form. Keep that as a separately frozen experiment; this diagnostic does not authorize promotion, parameter tuning or changing today's defaults.
