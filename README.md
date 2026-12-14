# F1 Intelligence

**Source Preview · Windows · No downloadable installer yet**

**Explore Formula 1 history, check a claim against the race record, and compare a prediction with what actually happened.** F1 Intelligence is an independent Windows desktop research app. Ask F1 is the front door; the advanced workspace keeps the detailed analysis and forecasting tools one click away.

![Ask F1 home screen with Explore history, Check a claim and Forecast a race](docs/images/ask-f1-home.png)

## What you can do

- **Explore history:** Ask who won a race or follow up about qualifying. Open the underlying grid and result records.
- **Check a claim:** Ask “Did Lando Norris win Silverstone from pole in 2025?” The app checks both parts against the local records: Norris won, but started third.
- **Explore driver form:** Use the advanced workspace to see recent results, teammate comparisons, constructor changes and practice versus race appearances.
- **Run or review forecasts:** Inspect winner and finishing-position distributions, reopen saved reports, and compare them with actual results. The app labels retrospective replays and assumption-based Quick Estimates separately.

- **[Replay Lab](F1_Frontend/REPLAY_LAB.md):** Compare the engine with recent form or a grid-only baseline in Advanced Workspace. Lock a saved historical forecast before revealing the result, or score a completed season. A local benchmark is required.

![Silverstone claim check showing Norris starting third and winning, with the records open alongside it](docs/images/ask-f1-claim-check.png)

[Read the Silverstone case study](docs/silverstone-case-study.md) · [Desktop guide](F1_Frontend/README.md) · [Engine CLI](F1_Prediction_Engine/README.md) · [Benchmark notes](F1_Prediction_Engine/BENCHMARK.md)

## Run it on Windows

Install Python 3.11 or newer with the Windows Python launcher and clone this repository. This is a source preview; the repository does not include an installer, the historical database or model weights.

```powershell
git clone https://github.com/Codi3And3rson/F1-Intelligence.git
Set-Location F1-Intelligence
.\F1_Prediction_Engine\setup.cmd
.\F1_Frontend\setup.cmd
.\F1_Frontend\launch.cmd
```

For history and the Silverstone claim check, follow the [pinned F1DB setup](docs/data-setup.md). **Try a demo** can show a labeled Silverstone excerpt without a database or model. The comparison follow-up needs a matching saved replay; personal replay files are not distributed. Astra is not a runtime dependency. The optional local language model helps interpret questions; the app checks evidence and the standalone engine calculates probabilities.

See the [Windows preview release checklist](docs/windows-preview.md) for what a future installer will include and how it will be verified.

## Scope and licenses

This is an independent research project, not affiliated with Formula 1 or the FIA. It does not provide live telemetry or calibrated live odds. Historical evaluations use retrospective records and do not establish which data was available before each race.

Original project code is [MIT licensed](LICENSE). F1DB data is separately licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Dependencies, model weights and external material retain their own terms. See [Third-party notices](THIRD_PARTY_NOTICES.md). Please do not contribute restricted timing data, FIA files, local paths, profiles or credentials.
