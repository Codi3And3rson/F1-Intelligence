# Windows preview release checklist

**Current status: source preview. No Windows installer is published.** The checkout's PowerShell installer is a developer helper: it expects existing Python environments, cache and data paths. It is not a clean-machine installer.

## What the first downloadable preview should contain

- App and required runtime only. No model weights, inference server, full race archive, FIA document archive, raw timing data, user profile, saved replay or credentials.
- First launch opens Ask F1. **Try a demo** can show a labeled, three-row Silverstone sample offline when no database is configured. It cannot run forecasts or substitute for the full history. Real history requires the separate [F1DB setup](data-setup.md).
- Optional local model setup remains separate. Normal lookups and the sample do not require a model. Keep local-model inference on loopback and make any external source links user-initiated.
- Release notes must list the version and source commit, exact supported Windows editions/architectures tested, package size, signing status, SHA-256, included components, network use, and paths created. Disclose what an update or uninstall preserves: projects, local chats, settings, the separately supplied database and models. Do not assume the uninstaller has these behaviors until tested.

## Release gates

- [ ] Produce an inventory from the **actual distributable** with component versions, upstream sources, licenses and notices, including transitive/bundled components. Preserve MIT for original code. Review the specific Qt modules and how the bundle satisfies [Qt's LGPL distribution obligations](https://www.qt.io/development/open-source-lgpl-obligations), if using LGPL Qt, including source availability and the user's ability to replace the library. Do not rely on the source repository's MIT license as a binary audit.
- [ ] Inspect the package and screenshots for restricted data, private paths, personal chats, saved reports, secrets and trademarked assets without permission. Keep F1DB source/version, license link and changes attached to distributed F1DB excerpts and derived data.
- [ ] From a clean, non-admin Windows account with **no existing Python, Qt, model, cache or data**, install and launch from the shortcut. Verify offline sample, missing-data handling, separate real-data onboarding, and optional model disabled. Check that no unannounced downloads happen.
- [ ] Test restart, upgrade and uninstall. Confirm shortcuts and program files are removed as documented, and user files remain unless the user explicitly selects deletion.
- [ ] Verify final artifact SHA-256 and Authenticode status; check first-download behavior. If unsigned, say so plainly. See [Microsoft's SmartScreen guidance](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation).
- [ ] Save clean-machine results, exact build commands and release notes with the candidate; publish a download only after these gates are reviewed.

## Forecast labels to keep

- **Quick Estimate:** assumption-based estimate; separate from benchmark scoring.
- **Retrospective replay:** evaluated after the event from historical data; not a recorded pre-race forecast.
- **Saved forecast:** retain its stage, source and timing evidence. Do not claim verified pre-cutoff availability unless the corresponding evidence was captured.
