# Changelog

## v1.5.0 — Reliability & Ease of Use (Unreleased)

**Fixed**

- **Empty Dockerfiles:** `dockerb template use` wrote an empty file because the templates were missing from the published package.
- **Dashboard crash:** Scan Issues (`i`) closed the whole dashboard when the LLM SDK was not installed.
- **Wrong status:** Stopped and crashed containers showed `HEALTHY` or `IDLE`. They now show the exit code or `OUT OF MEMORY`, and failing health checks show `UNHEALTHY`.
- **Ignored settings:** The `[monitor]` section of the config file now takes effect.
- **Logs:** Scrolling up no longer snaps back to the bottom, colored logs display correctly, and scan results no longer mix with logs.
- **AI answers:** Text in brackets such as `uvicorn[standard]` was dropped or crashed the command, and answers with text around the JSON were rejected.
- **Piped output** no longer crashes on Windows.
- **Templates:** Fixed `rust` (shipped a placeholder program), `cpp`, `angular`, `bun`, `go`, `rails`, `ktor`, `gradle`, `spring` and `nextjs`.

**Improved**

- **Instant start:** `dockerb monitor` shows your containers right away and loads the rest behind them. Other commands start faster too.
- **Faster polling:** A dashboard refresh takes a fraction of a second instead of several, rows update in place, and columns no longer shift.
- **No restart needed:** The dashboard waits for Docker if it is not running yet, instead of exiting.
- **Guided `dockerb init`**, and `dockerb env` now separates real problems from optional features.
- **Safer remove:** `x` asks for confirmation.
- **Privacy:** Values that look like credentials are masked before anything is sent to an LLM.
- **`dockerb suggest`** works without recorded history, accepts a folder for `-f`, explains errors clearly, returns a non-zero exit code on failure, and can repeat the previous answer with `--last`.
- **`dockerb template <name>`** works as a shortcut.
- **Docker contexts** (Colima, Docker Desktop on Linux) are detected.

**Changed**

- Metrics older than 7 days are deleted when the monitor starts. Set `history_days = 0` to keep everything.
- Now requires `textual>=4.0`, `docker>=7.0` and `rich>=13.3.3`.

## v1.4.0 — Feature Cleanups, Tuning and Bug Fixes (2026-08-08)

- **Removed Providers:** Removed Gemini, Groq, and Ollama LLM support. Only OpenAI and Anthropic models are supported.
- **Removed `dockerb fix`:** The `fix` command has been removed from the CLI.
- **Strict Configuration:** `provider`, `model`, and `api_key` are now all strictly required in `.dockerbrainrc`.
- **Provider Rename:** Renamed internal provider key from `claude` to `anthropic` to match the pip extra (`dockerbrain[anthropic]`).
- **Idle Detection Tuning:** Lowered idle CPU threshold from `0.5%` to `0.1%` and consecutive polls from `10` to `5` for faster zombie container detection.
- **Removed Pre-commit Hook:** Pre-commit hook support has been removed.

## v1.3.1 — Minor UI Performance Overhaul (2026-08-06)

- **UI performance Improvement:** Completely rewrote the `dockerb monitor` table rendering logic to use in-place cell updates instead of full DOM rebuilds. The UI performance is now better than before.
- **Log Jitter Fix:** Fixed a severe bug where background stat polling would reset the cursor position and trigger aggressive layout jumping while reading logs.


## v1.3.0 — TUI Refactoring & UX Improvements (2026-08-05)

- **UX Overhaul:** Added the `e` (Expand) hotkey to toggle fullscreen container logs.
- **Scroll Fix:** Resolved a UI bug where the log pane would constantly snap to the bottom during background polling.
- **TUI Cleaner Footer:** Disabled dynamic footer resizing and prevented the `q` (Quit) intercept popup for a much stabler layout.
- **New Templates:** Added 5 new `dockerb template` options: `php`, `python`, `cpp`, `swift`, and `ktor` (Now 30 total).
- **Optimizer Rules:** Replaced outdated rules with a critical `running_as_root` security rule to catch unsafe privileged containers.
- **Architecture Refactor:** Massive internal refactoring. Decoupled frontend presentation from backend Docker mutations via Mixins, and extracted pure metrics logic for better testing.

## v1.2.1 — Expanded Models Support & Log Scanning (2026-04-09)

- **New Providers:** Added support for **ChatGPT** and **Claude** models.
- **Container Issue Scanning:** Added the `i` (Scan Issues) hotkey in the Logs tab of `dockerb monitor`. Instantly scans root-cause analysis for any crashed, stopped, or dead container directly into the UI.
- **Log Improvements:** Docker logs inside the TUI are now cleanly parsed and automatically translated to your local system timezone (`HH:MM:SS`) for easier readability.
- **Minor Bug Fixes:** Fixed some issues in the TUI.

## v1.1.0 — Monitor UX Overhaul (2026-04-06)

- **Interactive TUI monitor** (`dockerb monitor`) with full keyboard-driven workflow

## v1.0 — Initial Release (2026-04-04)

- Real-time container monitoring with live Rich dashboard
- Rule-based optimizer with 5 built-in rules (idle, memory hog, no limit, high restart, stale image)
- LLM based suggestions for containers and Dockerfiles via `suggest`
- LLM based auto-fix for containers and Dockerfiles via `fix`
- 25+ curated Dockerfile templates via `template`
- Multi-provider LLM support: Gemini, Groq, Ollama
- Single-file configuration via `.dockerbrainrc`
- SQLite-backed metrics and LLM based suggestion history
- `pre-commit` hook support
