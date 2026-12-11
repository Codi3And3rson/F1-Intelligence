# F1 Intelligence

A standalone Windows desktop app and statistical prediction engine for Formula 1 research. The app and engine do not require Astra, an LLM, or cloud inference.

- [Desktop setup](F1_Frontend/README.md)
- [Engine setup and CLI](F1_Prediction_Engine/README.md)
- [Engine benchmark notes](F1_Prediction_Engine/BENCHMARK.md)

This is a private development repository. The local data-acquisition workspace is separate from this source snapshot: the source archives, manifests, reports, models, virtual environments and runtime profiles are not included. To run against a local verified F1DB archive, configure the app's data root to that acquisition folder, or supply `--data-root` before the engine subcommand. See the engine README for the pinned version and prerequisites. Do not add restricted timing or FIA files to this repository.

Forecasts are research outputs, not calibrated live odds. Historical replays use a retrospective source snapshot and do not certify what was published at each historical cutoff.

