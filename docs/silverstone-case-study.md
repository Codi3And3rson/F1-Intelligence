# Case study: A pit-lane start exposed a missing-grid bug

In a replay of the **2025 British Grand Prix**, the application expected Lando Norris to finish fourth. He won. The interesting part was not just the missed pick: the replay had ignored the starting grid.

One entrant started from the pit lane. The original desktop workflow treated the unnumbered slot as a missing grid and fell back to roster-only for the entire field, dropping 19 valid grid positions. The correction preserves those positions and marks the pit-lane entrant explicitly. It does not invent a grid slot or assign an unsupported pit-lane penalty.

The Ask F1 demo starts with a simpler question: **“Did Lando Norris win Silverstone from pole in 2025?”** It checks the recorded starting grid and classification separately, shows that Norris started third and won, and links the evidence. A follow-up can open a matching saved replay in the advanced comparison view. The replay was generated after the event and is not proof of real-time predictive accuracy.

## What to verify

1. The grid retains its numbered slots and any gaps.
2. The pit-lane entrant remains in the model field.
3. A saved comparison opens without rerunning the forecast.
4. The race outcome is used to score the replay, not as a forecast input.

Source: [F1DB v2026.23.0](https://github.com/f1db/f1db/releases/tag/v2026.23.0), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), race ID 1137 for the grid and result. See the [desktop comparison guide](../F1_Frontend/README.md#compare-a-saved-forecast-with-local-results) and [benchmark notes](../F1_Prediction_Engine/BENCHMARK.md).
