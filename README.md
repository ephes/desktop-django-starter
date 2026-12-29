# Desktop Django Starter

Minimal, attendee-facing starter for shipping a Django app inside Electron with a bundled Python runtime, now with experimental Tauri and Positron shells for local comparison work.

**Documentation: [desktop-django-starter.readthedocs.io](https://desktop-django-starter.readthedocs.io/en/latest/)**

This repository now includes a runnable development slice, a staged packaged-backend slice, a sign/notarization-aware GitHub packaging slice, plus experimental Tauri and Positron ports: a tiny Django app served locally and supervised by Electron or Tauri, plus an in-process Positron shell that keeps the shared Django core under `src/`. Electron remains the baseline release lane, while Tauri now also has a GitHub-hosted artifact workflow and an experimental connected updater path built around the official Tauri updater plugin.

## Intent

- Be the canonical teaching repo for the DjangoCon Europe 2026 talk/blog cycle.
- Stay minimal, generic, and easy to adapt to an existing Django app.
- Show the hard parts people should not have to rediscover from scratch: process lifecycle, local runtime packaging, localhost boot, and cross-platform expectations.
- Use `djdesk` as reference material for packaging/build patterns only, not as the starter baseline.

## Current Status

Runnable starter slices:

- Django 6.1.4 project under `src/desktop_django_starter/`
- tiny server-rendered CRUD demo app under `src/example_app/`, themed as "My Ponies" in the Flying Stable presentation layer, with three starter ponies seeded on the first packaged launch for a brand-new per-user database in the current `v0.1.5+` line
- background task visualization demo under `src/tasks_demo/`, themed as "Stable Routines", with animated pulse-ring indicators, polling-based live updates, and real execution through Django's built-in `django.tasks` with the `django_tasks_db` database backend on SQLite; Clear Finished Routines removes done/failed history and its verified, exclusively owned terminal queue results while queued/running routines keep working
- My Ponies shows 20 rows per page with native navigation. Edit and release
  confirmations detect changes made in another window; reload the current pony
  after a conflict. Edit conflicts keep your submitted input for comparison.
  Release All Ponies confirms the whole stable count and refuses changes made
  anywhere in the stable since that page loaded. Reload before confirming again.
  Run `just migrate` in development to install the SQLite inventory revision
  used by the confirmation. Packaged startup applies it automatically.
- Desktop shell startup marks tasks interrupted by the last quit as failed, after
  migrations and after the previous shell worker has stopped. Queued routines
  stay queued and run on that start. Regular Django and standalone
  worker startup leave routine rows alone.
- Start Routine admits at most 16 queued/running routines globally; a full queue
  returns a retryable refusal, shown on the page, without creating a routine or
  backend result.
- Unexpected routine failures display a fixed safe category; stored tracebacks
  stay out of page and JSON output. Shell activity reads both counters together.
- Routine pages and polls show every queued/running routine plus the 100 most
  recently completed routines. Polling rechecks active rows after reading the
  queue so a concurrent claim is visible and cleared rows are omitted.
  Older history stays in SQLite until Clear Finished
  Routines removes it; the demo has no history pagination. SQLite indexes bound
  routine polling work to active rows and the history window. Shell activity
  counts queued and running tasks on queues served by the shell worker.
  Run `just migrate` after updating a development checkout. Packaged startup
  applies the index migrations before serving.
- Electron 45 shell under `shells/electron/`
- Tauri 2 shell under `shells/tauri/` for local experiment scope, using the same staged backend contract and child-process worker model
- Positron shell under `shells/positron/` for local experiment scope, running Django plus the optional task worker in-process inside a Toga web view
- localhost startup on `127.0.0.1` with a random port and `/health/` readiness polling
- Electron per-session shell-to-Django auth token support, passed to Django through the child-process environment and injected only for the exact local Django origin
- Tauri and Positron per-session shell-to-Django auth token support through a Django bootstrap URL that sets an HttpOnly same-origin cookie before redirecting to the app
- Electron session capability requests and checks deny by default, including remote embeds; trusted-app opt-in stays explicit in the main process (see [frame permissions](docs/shells/electron.md#frame-permissions))
- Electron popups always deny child windows; native outbound dispatch requires an exact Django referrer, so foreign or unknown embed requests do not open the OS browser (the starter sets `SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"` because Django's default `same-origin` strips that referrer)
- minimal preload bridge for opening the app-data folder
- staged packaged-backend flow under `.stage/backend/` with a bundled Python runtime, installed app dependencies, collected static assets, and `desktop_django_starter.settings.packaged`
- packaged-like Electron launcher that exercises the staged bundled-runtime contract locally, including the supervised task worker
- experimental packaged-like Tauri launcher plus local host-bundle build paths, including a prepared but unverified Windows NSIS installer path, a macOS DMG path, a GitHub-hosted artifact workflow, and signed updater-bundle support when a Tauri updater signing key is configured
- experimental Positron local start/smoke path plus a local macOS build/DMG path through Briefcase, with ad-hoc signing explicitly documented as local-only
- on-demand GitHub Actions packaging for macOS, Windows, and Linux, with downloadable workflow artifacts, Electron updater metadata, per-platform SHA-256 checksum files, env-driven macOS signing/notarization scaffolding, optional Windows signing inputs, optional draft GitHub Release publication for the Electron lane, and `just` helpers for triggering and fetching them

Electron now has an implemented connected updater path through `electron-updater` and `electron-builder` release metadata. The app exposes this as `Help > Check for Updates...` in the Electron main process, not through Django or a broader preload bridge. By default, the packaged update feed follows the build context GitHub repo slug (`GITHUB_REPOSITORY` in Actions, otherwise the local `origin` remote) unless `DESKTOP_DJANGO_UPDATE_GITHUB_OWNER` plus `DESKTOP_DJANGO_UPDATE_GITHUB_REPO`, or `DESKTOP_DJANGO_UPDATE_URL`, override it. Electron updater checks only see published GitHub releases, not drafts. Tauri now also has an experimental connected updater path through `tauri-plugin-updater`: packaged builds can check a configured HTTPS endpoint after the first main-window load when `DESKTOP_DJANGO_TAURI_UPDATE_ENDPOINTS`, `DESKTOP_DJANGO_TAURI_UPDATE_PUBLIC_KEY`, and signed updater artifacts are in place. Full production release automation is still not claimed: the repo now records a real signed/notarized macOS packaged update dry run performed on April 12, 2026, from installed `0.1.2` to published `v0.1.4`, proving detection, download, restart/install, and `app.sqlite3` persistence. A real Windows NSIS update dry run is still required before Electron can claim release-validated updater readiness, and Tauri still does not claim release parity. Manual installer replacement remains the baseline for air-gapped environments.

Electron and Tauri load the Django UI over `http://127.0.0.1:<random-port>`, while Positron serves the same Django app from an in-process WSGI server on a random localhost port. That localhost-only bind plus a random port is a real baseline, and the shells now add a per-session shell-to-Django auth token. Electron passes `DESKTOP_DJANGO_AUTH_TOKEN` to Django and injects `X-Desktop-Django-Token` only for the exact local Django origin. Tauri and Positron pass the same setting to Django, then open their web views through `/desktop-auth/bootstrap/?token=...&next=/`; Django validates the token, sets an HttpOnly same-origin cookie, and redirects to the app URL without the token. Bootstrap responses, including rejected launches, send `Cache-Control: private, no-store` and `Referrer-Policy: no-referrer` because the launch URL carries a credential. Every response while shell authentication
is configured or required also sends `Cache-Control: private, no-store`, including
HTML, task JSON, denied requests and (in packaged mode) static assets; the
development `runserver` serves `/static/` before middleware runs. Development without shell
authentication also sends `Cache-Control: no-store` on `/desktop/activity/` so
quit checks always request fresh task counts. The token does not replace CSRF and is not exposed through preload, a shell bridge, or normal page JavaScript. CRUD and task mutations require both shell authentication and a valid Django CSRF token; any supplied Origin must match an allowed origin. A shell header or cookie alone is insufficient. Tauri and Positron use the bootstrap cookie path because their current web view APIs do not provide the same Electron-style external-localhost per-request header injection hook. On Windows, Electron currently shuts down Django and `db_worker` with explicit forced child-process tree termination via `taskkill /t /f`, which is acceptable for this starter slice but is not the same as a graceful drain or a more advanced production cleanup strategy.

The example app uses a branded presentation layer called "Flying Stable" (a Pegasus/pony theme) to demonstrate that the starter can carry a real visual identity while remaining a generic teaching scaffold underneath. The theme includes a dark topnav with logo and brand name, teal page headers with background images, a content panel with toolbar, a sticky footer, CSS custom-property design tokens, SVG empty-state illustrations, an in-page delete-confirmation modal, client-side form validation with themed error messages, a splash screen at `/splash/` that Electron now shows during backend startup, and packaged app icons generated in `shells/electron/assets/icons/` and `shells/tauri/src-tauri/icons/` from the shared source art under `assets/brand/`. Item statuses are themed as Grazing (backlog), Galloping (active), and Show Ready (done). In the current `v0.1.5+` starter, brand-new per-user desktop databases get a small first-run pony roster through the explicit `seed_demo_content` management command after migrations create `app.sqlite3`; Electron and Positron resume interrupted first-run seeding on the next launch. Existing databases stay untouched, and using "Release All Ponies" keeps the stable empty on later launches. Development mode includes `django-browser-reload` for auto-reload.

Electron preserves unsafe session markers and refuses startup when orphan recovery
cannot be confirmed. Failed update handoffs exit with a restart-required message.
See [session recovery](docs/shells/electron.md#session-recovery-failures) for repair
and retry guidance.

## Docs

- [`docs/specification.md`](docs/specification.md): main product and technical specification
- [`docs/architecture.md`](docs/architecture.md): intended runtime model and draft repo shape
- [`docs/decisions.md`](docs/decisions.md): repo-local decisions captured from the initial planning pass
- [`docs/release.md`](docs/release.md): packaging secrets, installer artifacts, and connected/offline manual update guidance
- [`docs/backlog.md`](docs/backlog.md): explicit follow-on work ready for implementation handoff
- [`docs/done.md`](docs/done.md): completed backlog entries after they are implemented
- [`docs/agent-use.md`](docs/agent-use.md): how coding agents should consume this repo and reuse its skill

The docs are built with Sphinx over the Markdown sources in `docs/` and are intended to be publishable on Read the Docs.

## Wrapping an Existing Django Project

To wrap another Django project in Electron, run `scripts/wrap` from inside the target repo:

```bash
cd ~/projects/my-django-app
~/projects/desktop-django-starter/scripts/wrap        # preflight only
~/projects/desktop-django-starter/scripts/wrap --run   # preflight + invoke agent
```

Or use the packaged CLI:

```bash
uvx desktop-django-starter init
uvx desktop-django-starter wrap --run
uvx desktop-django-starter wrap --run --harness pi --model openai-codex/gpt-6.2-sol
```

`--run` starts Claude or Codex interactively in your terminal. They ask for
approval as set in their own configuration, and preflight shows which rule
applies. Without a terminal they cannot ask, so the run stops before launch.
`--skip-approvals` runs Claude or Codex unattended without asking, and Codex
without its sandbox. Mistakes can then reach files outside the project, so use
it only in an isolated environment. Pi has no approval prompts and always runs
without asking.

`dds init` saves a default harness and optional model in user-level config. Then
`dds wrap --run` resolves the harness in this order: explicit `--harness` or
`--agent`, saved config, then auto-detect when exactly one supported harness is
installed. If no config exists yet and stdin is a TTY, `wrap --run` launches
the same setup flow inline; non-interactive runs fail clearly instead of
prompting. With `--skip-approvals`, `dds` streams concise Claude progress. See
[`docs/agent-use.md`](docs/agent-use.md) for details.

Saved models apply only to the harness they were saved with. An explicit
`--model` takes precedence over a saved model. If you switch harnesses without
a model, Pi uses `openai-codex/gpt-6.2-sol` and the other harnesses use their
CLI defaults. Switching harnesses during `dds init` starts the optional model
prompt empty. Keeping the harness pre-fills its saved model.

For Codex and Pi, `dds wrap --run` checks the selected OpenAI model before
launch. The approved IDs are `gpt-6.2-sol` and `gpt-6.2-astra`. The check
applies to recognized bare OpenAI IDs and `openai/` or `openai-codex/`
references. To replace an older saved model, run `dds init` or pass
`--model gpt-6.2-sol` for Codex or `--model openai-codex/gpt-6.2-sol` for Pi.
Other provider references and the native Codex default follow the harness's
own model configuration.
`dds doctor` flags any saved model that fails this check and shows how to
replace it. This is setup advice when core checks pass.
`dds init` applies the same check. It re-prompts for an unapproved OpenAI
model and does not keep an unapproved saved model when you press Enter.
The source-checkout `scripts/wrap --run --agent pi` also launches
`openai-codex/gpt-6.2-sol`.

`dds doctor` and `dds wrap` run a timed `node --version` check on the
executable found in an absolute PATH directory. A `node` resolved from the
current directory or a relative PATH entry is reported and never run.
Node.js 22.12 or newer is required; pre-release suffixes such as `-rc.1` are
accepted. A missing or unusable runtime fails Doctor's core checks and blocks `dds wrap --run`
before harness launch. Plain `dds wrap` warns and prints the manual commands
when its other checks pass.

`dds wrap --emit-prompt` works offline without setup and substitutes only full
starter-path prefixes, preserving literal relocated paths and similar text.
Unreadable UTF-8 templates fail with a CLI diagnostic. Project discovery lists
nested/multiple roots while excluding hidden, environment and dependency trees
and directory symlinks; failed discovery prevents harness launch.

Preflight reports when `git rev-parse` or `git status` cannot start. A failed
Git inspection blocks wrapping even with `--force`, also in `scripts/wrap`. That flag permits known
uncommitted changes and an existing `electron/` directory. Command failure
diagnostics are truncated to 800 UTF-8 bytes.
Move or remove a file or dangling symlink at `electron` before wrapping.

With `--skip-approvals`, Claude completion requires exactly one terminal `result` with `is_error: false`
(and `subtype: success` if present), plus exit code zero. Missing, malformed,
duplicate or error results fail even when the process exits zero; nonzero child
exit codes are preserved. Stream records are limited to 1 MiB each, including
the newline, before UTF-8 decoding or JSON parsing. Larger records, such as a
screenshot that Claude reads, are skipped with a note; an oversized final result
counts as missing. Progress output is truncated to 4096 UTF-8 bytes per event;
records are processed without retaining a transcript.

For local-model experiments with Ollama, benchmark the real wrap prompt against a
clean target repo before you run the agent:

```bash
ollama serve
~/projects/desktop-django-starter/scripts/bench-wrap-local-models \
  --target ~/projects/django-resume \
  --pull
```

That script captures the resolved wrap prompt, adds a small repo snapshot, and
reports prompt and generation tokens per second for each tested model. By
default it disables model-native thinking so visible output is comparable across
models.

For smaller local models that drift on the one-shot wrap prompt, the repo also
includes an experimental staged workflow under
[`skills/wrap-existing-django-in-electron-staged/`](skills/wrap-existing-django-in-electron-staged/).
It starts with a deterministic scaffold step and then runs narrower Electron,
Django, and fix-from-failures prompts instead of one broad unattended run.

The scaffold prepares the wrapped target for those later stages by:

- adapting the brittle Electron identity and path boilerplate up front, including `electron/package.json`
- recording deterministic target facts in `electron/wrap-target.json`, including development and packaged manage/settings paths
- laying down the common Django desktop baseline for Stage 3 so the model verifies or narrows it instead of inventing it from scratch
- enabling the wrapped Electron runtime's desktop auto-login defaults, with a single-user fallback when no username override is configured
- appending target-side `just` recipes such as `just desktop-install`, `just desktop-stage`, `just desktop-packaged-start`, and `just desktop-smoke`
- adding a small native Home, Back, and Forward menu, plus minimal in-page back-to-list links for known wrapped-template shapes such as `django_resume`'s `headwind` pages

Stage 2 and Stage 3 are both verification-first and stop-early. Once the
required checks for a stage pass, the model should end that stage instead of
re-reading scaffolded files. If a wrapped app still has no persistent in-page
navigation after the native menu is in place, Stage 3 may add the smallest
possible Django-side home/list link.

The Django-side scaffold handles common flat settings modules, common
`settings/` package layouts, and targets with no committed seed SQLite
database. It still assumes conventional Django settings and a recognizable
`urlpatterns = [` layout rather than arbitrary project structure.

## Agent Consumers

- `llms.txt`: concise repo entry point for coding agents
- `scripts/wrap`: front-door command for agent-driven wrapping of a target Django project
- `skills/wrap-existing-django-in-electron/SKILL.md`: reusable workflow for adapting an existing Django project to an Electron shell
- `skills/wrap-existing-django-in-electron-staged/SKILL.md`: experimental staged workflow for smaller local models and reset-and-rerun wrap experiments
- `docs/agent-use.md`: agent-oriented usage notes and guardrails

## Development

Electron activity checks (used by the quit guard) have a one-second elapsed
deadline and a 16 KiB raw-byte limit and reject non-200, truncated or malformed
responses; a failed activity read keeps the existing quit fallback. Loopback
regressions run with `npm --prefix shells/electron test`.

- `just install`: install the local environment with `uv`
- `just clean`: remove generated build outputs and caches while preserving the local demo database (`db.sqlite3`)
- `just migrate`: apply the local SQLite migrations
- `just backend-dev`: run the Django app directly on `127.0.0.1:8000`
- `just task-worker`: run the single background task worker for `/tasks/` without Electron
- `just electron-install`: install Electron dependencies
- `just electron-start`: start the Electron shell, which launches Django plus one background task worker on a random localhost port
- `just tauri-install`: install Tauri shell dependencies
- `just tauri-test`: compile-check the Tauri shell with `cargo test`
- `just tauri-start`: start the Tauri shell, which launches Django plus one background task worker on a random localhost port
- `just tauri-smoke`: start the Tauri shell and auto-exit after the first page load
- `just tauri-packaged-start`: rebuild the shared staged backend and launch the Tauri shell against the packaged runtime contract
- `just tauri-packaged-smoke`: rebuild the shared staged backend, launch the Tauri shell against the packaged runtime contract, and auto-exit after the first page load
- `npm --prefix shells/tauri run smoke:build` builds and launches the current runnable Tauri bundle with bounded artifact discovery and separate execution and process cleanup deadlines. See [Tauri smoke validation](docs/shells/tauri.md#current-build-packaged-smoke).
- `just tauri-build`: build a local Tauri host bundle, defaulting to `dmg` on macOS, `nsis` on Windows, and `appimage` on Linux
- `just positron-install`: install the Positron shell environment with `uv`
- `just positron-check`: run Django's system checks from the Positron shell environment
- `just positron-start`: start the Positron shell, which runs Django plus one background task worker in-process
- `just positron-smoke`: start the Positron shell and auto-exit after the first page load
- `just positron-icons`: preflight tools, stage and publish icons with rollback on ordinary failures; regenerate `shells/positron/resources/app-icon.png` and, on macOS, `app-icon.icns` from `assets/brand/flying-stable-app-icon.svg`
- `just positron-create`: create the local macOS Briefcase app scaffold for Positron
- `just positron-build`: build the local macOS Positron app bundle
- `just positron-package-dmg`: package a local macOS Positron DMG with Briefcase ad-hoc signing
- `npm --prefix shells/electron run icons`: regenerate the packaged app icon PNG and macOS ICNS from `assets/brand/flying-stable-app-icon.svg` into `shells/electron/assets/icons/` (requires `rsvg-convert` from `librsvg`; macOS uses the built-in `iconutil` for ICNS output)
- `npm --prefix shells/tauri run icons`: regenerate the Tauri icon set in `shells/tauri/src-tauri/icons/` from the same shared SVG source

The generated Electron icon outputs under `shells/electron/assets/icons/` are kept in the repo so a fresh clone can still run the shell and packaging flow before local icon-tooling is installed.
- `just packaged-stage`: build the staged packaged-backend bundle under `.stage/backend`, including the bundled Python runtime
- `just packaged-start`: rebuild the staged bundle and launch Electron in packaged-like mode against the staged bundled runtime
- `just packaged-smoke`: rebuild the staged bundle and run a packaged-like Electron smoke launch that auto-exits after load; it exits with status 1 and prints the reason if the app is already open, startup fails or the first page does not load without an HTTP error
- `just package-dist`: build a local desktop package for the current host target (defaults to `--mac dmg`)
- `just package-dist-dir`: build an unpacked local desktop app for the current host target
- `just github-package`: trigger the GitHub Actions cross-platform packaging workflow for the current branch
- `just github-package-download <run-id>`: download a specific packaging workflow run into `dist/github-actions/<run-id>/`
- `just github-package-latest-run`: print the latest successful packaging workflow run id for the current branch
- `just github-package-latest-path`: print the local path for the latest complete downloaded Electron run
- `just github-package-download-latest`: download the latest successful packaging workflow run for the current branch
- `just github-release-verify <tag>`: check that a draft Electron GitHub Release has the full hosted asset set before publishing
- `just github-release-publish <tag>`: verify the hosted asset set and then publish the draft Electron GitHub Release
- `just github-package-tauri`: trigger the Tauri GitHub Actions packaging workflow for the current branch
- `just github-package-tauri-download <run-id>`: download a specific Tauri packaging workflow run into `dist/github-actions/tauri/<run-id>/`
- `just github-package-tauri-latest-run`: print the latest successful Tauri packaging workflow run id for the current branch
- `just github-package-tauri-latest-path`: print the local path for the latest complete downloaded Tauri run
- `just github-package-tauri-download-latest`: download the latest successful Tauri packaging workflow run for the current branch
- `just dev`: same as `just electron-start`
- `just docs`: build the docs and open the generated site
- `just docs-serve`: run a live-reloading local docs server
- `just loc` prints a `cloc` summary and a per-directory code breakdown. When
  `cloc` is absent, the Python fallback includes Rust sources and prunes
  directories such as `.venv`, `node_modules` and `__pycache__` at any depth.
  Project-specific exclusions such as Tauri's Cargo target directory match
  paths relative to the repository root. Without Rich, empty results render
  table headers and borders, and the Python fallback also prints a zero-valued
  `SUM` row.
- `just test`: run the Django and docs test suite
- `npm --prefix shells/electron test`: run the Electron Node-side tests
- `just typecheck`: run mypy on Python source and `node --check` on all JavaScript files
- `just check`: run the default full validation suite: lint, typecheck, Python tests, Electron Node-side tests, `dds` CLI tests, and docs build
- `just cli-test`: run the packaged wrapper CLI test suite
- `just stage-sources`: write the filtered copy of the project files to `.stage/source/` that Positron and `just build` package
- `just build`: build the Python package metadata scaffold
- `just cli-build`: build the PyPI wrapper package used by `uvx desktop-django-starter ...`
  The recipe checks the wheel and reads the source archive through the gzip
  trailer before replacing `cli/dist`. A failed check leaves the previous build in place.

For `just loc`, one `cloc` scan has a 30-second execution timeout. The language
summary and directory breakdown use the same per-file counts, and the report
shows the `cloc` version from that scan.
A timeout, startup failure, or failed run exits nonzero without printing a success
summary or falling back to Python; timed-out direct child processes are killed
and reaped by `subprocess.run`. Output is captured in temporary files so inherited
output handles cannot keep timeout cleanup waiting on pipes. This cleans up the
direct child; descendant processes are not terminated by this command.

GitHub Actions runs the same typecheck commands with locked Python dependencies
on Linux, macOS, and Windows (using Bash for the JavaScript syntax-check loop),
alongside lint, Python/CLI tests, Electron Node-side tests, and the docs build.

## Quickstart

You need Git, [`uv`](https://docs.astral.sh/uv/) and [`just`](https://just.systems/).
The Electron shell needs Node.js 22.12 or newer (required by Electron 45); CI uses Node 22.
Electron 45 apps run on macOS 13 (Ventura) or newer and on 64-bit Windows and Linux only.

1. `git clone https://github.com/ephes/desktop-django-starter.git && cd desktop-django-starter`
2. `just install`
3. `just electron-install`
4. `just dev` (the first start downloads Electron and can take a few minutes)

For backend-only work, use `just backend-dev`.
When you need the real `/tasks/` demo outside Electron, run `just task-worker` in a second terminal.

For the experimental Tauri shell, use `just tauri-install` once and then `just tauri-start`. The Tauri path keeps the same localhost Django plus `db_worker` subprocess model as Electron, now with a shell-local startup splash while backend bootstrap runs in the background. Tauri generates a per-session auth token, passes it to Django, uses `X-Desktop-Django-Token` for readiness polling, and opens the web view through Django's HttpOnly-cookie bootstrap URL because Tauri does not currently provide the same external-localhost outgoing request header hook that Electron uses. Its Tauri-side assets now use a minimal CSP for the local splash/bootstrap surface, not as a claim of release-grade hardening for the Django pages loaded over `http://127.0.0.1:<random-port>`. On Unix, Tauri now also follows Electron's shutdown shape more closely by sending `SIGTERM` first and only forcing the child process down after a 2-second grace period. This slice now also includes `.github/workflows/tauri-packages.yml`, which uploads Tauri installer artifacts plus updater payloads and `.sig` files when `TAURI_SIGNING_PRIVATE_KEY` is configured. The packaged Tauri app checks its configured updater endpoint after the first main-window load, but only when `DESKTOP_DJANGO_TAURI_UPDATE_ENDPOINTS` plus `DESKTOP_DJANGO_TAURI_UPDATE_PUBLIC_KEY` were present at build time or are supplied at runtime. Tauri is still not a release-parity path: Electron remains the more complete release lane, Tauri does not publish GitHub Releases here, signing/notarization parity is not wired, and Windows installer install/run validation still requires a real live Windows machine. The current Tauri NSIS config keeps Tauri's default `downloadBootstrapper` WebView2 behavior rather than claiming an offline-ready embedded runtime.

For the experimental Positron shell, use `just positron-install` once and then `just positron-start`. The Positron path intentionally keeps a different runtime model: Django and the optional `tasks_demo` worker run in-process on threads, the web view starts through Django's HttpOnly-cookie bootstrap URL, and there is no splashscreen-parity requirement on macOS. It now also enforces a single running instance per app-data directory with a lock file, always boots Django with the packaged settings module so the local shell exercises the desktop-style SQLite and staticfiles path, and refreshes collected static files on startup without clearing the cache directory each time. Its update strategy in this repo is manual-only for now: build a newer local macOS DMG with Briefcase and replace the installed app manually. This repo does not treat Briefcase development refresh commands as end-user auto-update.

For the packaged-mode staging slice, use `just packaged-start`.
The `.stage/` directory is rebuilt on each packaged staging run and should be treated as ephemeral.

For GitHub-built Electron install artifacts, use `just github-package` and then `just github-package-download-latest` once the workflow succeeds. The download helpers require `uv`, the GitHub CLI, and an authenticated `gh` session and place per-platform artifacts under `dist/github-actions/<run-id>/`. `just github-package-latest-run` prints the current latest run id, `just github-package-download-latest` records the run id in `dist/github-actions/latest-run.txt`, attempts to create `dist/github-actions/latest` as a symlink when the local platform allows it, and `just github-package-latest-path` checks the symlink, then the text receipt, then the highest complete numeric run ID.
For the draft GitHub Release created by `publish_release=true`, use `just github-release-verify v<version>` before publishing it. `just github-release-publish v<version>` runs the same verification and only flips the release out of draft mode after each expected macOS, Windows, Linux, and `latest*.yml` asset appears exactly once with a positive integer byte size. Verification is read-only by default; each `gh` command has a 30-second timeout. Failures return nonzero, and an uncertain edit is never automatically retried. See the release guide for diagnostics and checksum glob requirements.
Pass a different branch as the first argument when needed, for example `just github-package my-branch`.

For GitHub-built Tauri artifacts, use `just github-package-tauri` and then `just github-package-tauri-download-latest` once the workflow succeeds. Those helpers place artifacts under `dist/github-actions/tauri/<run-id>/`, record the last downloaded run in `dist/github-actions/tauri/latest-run.txt`, attempt to create `dist/github-actions/tauri/latest` as a symlink when the local platform allows it, and keep the same branch-selection behavior as the Electron helpers.

Both download helpers verify the platform SHA-256 manifests before replacing
a cached run. The latest-path helpers skip runs that fail the same check.

Both hosted workflows currently build one architecture per platform: macOS arm64 on `macos-latest`, plus Windows x64 and Linux x64 on the hosted runners.

## Packaging, Signing, and Manual Updates

Local packaging remains usable without any signing secrets:

- `just package-dist` builds a host-native installer artifact for the current machine
- `just package-dist-dir` builds an unpacked app directory for local inspection
- `just tauri-build` builds a local Tauri host bundle; the default target is `dmg` on macOS, `nsis` on Windows, and `appimage` on Linux

The Tauri packaging path is explicitly narrower than Electron in this slice:

- it reuses `.stage/backend` as bundled resources
- it now includes `.github/workflows/tauri-packages.yml`, an official-style `tauri-action` workflow in build-only mode with explicit artifact uploads, updater bundles, signatures, and checksum manifests
- it now applies a minimal CSP to Tauri-served shell assets such as the local splash window, while the Django UI still loads over localhost and is not presented as production-hardening
- it keeps Tauri's default Windows `downloadBootstrapper` WebView2 installer behavior rather than switching to the much larger `offlineInstaller`
- it does not add GitHub Release publication or signing/notarization parity with Electron
- installer install/run validation still requires a real live Windows machine and is not proved by CI alone

The Positron packaging path is also explicitly narrower than Electron:

- it is local-only and not part of `.github/workflows/desktop-packages.yml`
- it uses Briefcase rather than the Electron/Tauri staged-backend subprocess model
- local macOS DMG packaging currently depends on `briefcase package macOS app --packaging-format dmg --adhoc-sign`
- the ad-hoc-signed app is suitable only for the local machine that built it and is not a release-grade artifact
- Positron updates are manual-only for now: build a newer local macOS DMG and replace the app manually
- there is no connected updater, hosted artifact lane, checksum lane, or GitHub Release publication flow for Positron
- it is not a release-parity path in this slice
- Windows packaged-build parity is not claimed for Positron in this slice

When signing credentials are present, `electron-builder` now uses them directly:

- macOS signing uses the normal `CSC_LINK` or `CSC_NAME` inputs plus `CSC_KEY_PASSWORD` when needed
- macOS notarization is enabled only when a complete Apple credential set is present; the recommended path is `APPLE_API_KEY` plus `APPLE_API_KEY_ID` and `APPLE_API_ISSUER`
- Windows signing is optional and secret-driven; `WIN_CSC_LINK` plus `WIN_CSC_KEY_PASSWORD` is the baseline path, with optional publisher/timestamp inputs documented in [`docs/release.md`](docs/release.md)

Primary Electron installer and updater artifacts in this starter:

- macOS: signed/notarized DMG when secrets are configured, otherwise an unsigned DMG; the Electron workflow also builds a ZIP artifact for the updater feed
- Windows: NSIS `.exe` installer, optionally signed
- Linux: AppImage output remains available, but Linux signing and verification are still out of scope for this slice

GitHub Actions packaging also writes SHA-256 manifests per platform artifact set and uploads Electron updater metadata such as `latest-mac.yml`, `latest.yml`, `latest-linux.yml`, and blockmap files.

Electron workflow manifests:

- macOS: `desktop-django-starter-macos-sha256.txt` for the DMG, ZIP, updater metadata, and blockmap upload set
- Windows: `desktop-django-starter-windows-sha256.txt` for the NSIS `.exe`, updater metadata, and blockmap upload set
- Linux: `desktop-django-starter-linux-sha256.txt` for the AppImage and updater metadata (blockmap data is embedded in the AppImage)

Tauri workflow manifests:

- macOS: `desktop-django-starter-tauri-macos-sha256.txt` for the DMG plus `.app.tar.gz` updater payload and optional `.sig` files
- Windows: `desktop-django-starter-tauri-windows-sha256.txt` for the NSIS `.exe` plus optional `.sig` files
- Linux: `desktop-django-starter-tauri-linux-sha256.txt` for the AppImage plus optional `.sig` files

Those checksum files are uploaded as separate workflow artifacts so an admin can verify the downloaded installer before promoting it into a connected release channel or transferring it through an offline/manual flow.

Connected and manual update model for this repo:

- connected Electron installs: publish the Electron artifacts and `latest*.yml` updater metadata to the configured update feed, and if using GitHub Releases make sure the release is published rather than left as a draft, then use `Help > Check for Updates...` inside the packaged app to check, download, and restart into the update
- connected Tauri installs: build with `DESKTOP_DJANGO_TAURI_UPDATE_ENDPOINTS`, `DESKTOP_DJANGO_TAURI_UPDATE_PUBLIC_KEY`, and `TAURI_SIGNING_PRIVATE_KEY`, host the generated updater bundle plus `.sig` files behind the configured HTTPS endpoint, then let the packaged app check on startup and prompt before download/install
- connected manual installs: download the installer plus its matching SHA-256 file from GitHub Actions artifacts, a GitHub Release, or your internal release channel, verify the checksum, then run the installer manually
- air-gapped installs: transfer the DMG or `.exe` plus its matching SHA-256 file through the approved offline channel, verify version and integrity, then run the installer manually
- local writable state survives reinstall/update because packaged mode keeps it under Electron's per-user app-data directory, with the SQLite database, media and cache stored per app version in `state/<version>/` (a new version starts from a copy of the previous version's state; see [`docs/release.md`](docs/release.md#what-survives-reinstall-or-update)) and packaged SQLite tuned for desktop use with `transaction_mode=IMMEDIATE`, WAL, `synchronous=NORMAL`, a 20-second timeout, and modest cache/mmap pragmas

## Staged Bundled Runtime Contract

The staged packaged-backend layout is now explicit enough to mirror a later packaged app:

- `.stage/backend/manage.py`: Django entrypoint kept at backend root
- `.stage/backend/src/`: app source tree
- `.stage/backend/python/`: bundled Python runtime plus installed dependencies
- `.stage/backend/staticfiles/`: collected static assets for `DEBUG=False`
- `.stage/backend/runtime-manifest.json`: runtime metadata that records the staged interpreter and launcher contract

Electron and Tauri packaged mode read `runtime-manifest.json` to locate the bundled interpreter, then invoke `manage.py` from the backend root. The current staged manifest records the interpreter as `python/bin/python3.14` on POSIX and is designed to allow `python.exe` on Windows.

The shell-neutral staging build now lives in `scripts/stage-backend.cjs`, which writes the staged backend once at the repo root so later shells can consume the same contract.

Staging needs `git` and a repository. It stages and builds the wheel from a private copy that holds the files git tracks plus new files it does not ignore, so an ignored `.env`, local database, upload or `local_settings.py` never reaches a package. Files named `.env*`, `local_settings.py` or `secret_key`, SQLite databases and `media/` ship only in their committed version, whatever local use changed. Staging lists what it left out; commit a file to ship it. Without git it stops.

Positron and `just build` use the same rule: `just stage-sources` writes that filtered copy to `.stage/source/`, and Briefcase and `uv build` read it instead of the checkout. The recipes run it themselves; run it first when you call `briefcase` by hand. `just cli-build` refuses to package files that the last commit does not contain.

Electron and Tauri now supervise two backend commands from that staged bundle:

- `manage.py runserver ...` for the local web app
- `manage.py db_worker` for the `/tasks/` demo worker, with queues selected by the shell

`just packaged-stage` installs the runtime dependencies from `uv.lock` (exported with hashes and installed with `--require-hashes`), then the project wheel without dependencies, so packaged builds ship the versions CI tested. A wrapped project without a `uv.lock` falls back to resolving from the index and prints a warning. Dependencies are installed into the staged runtime under `backend/python/lib/python3.14/site-packages` on the current macOS/Linux path. On Windows, the same contract is expected to resolve inside the staged `python/` tree rather than the repo environment.

Staging also removes `pip`, its entry points and metadata, and the stdlib `ensurepip` seed from the staged runtime, and fails if any of them remain after the package installs: the packaged app never installs packages at runtime, and those installers carry their own vendored CA bundles. The starter's runtime dependencies ship no CA list either, so the packaged runtime contains no CA bundle of its own; Python's `ssl` defaults are unchanged and use the host's certificates: OpenSSL's default certificate file and directory on macOS and Linux (on macOS `/etc/ssl/cert.pem`, which does not include certificates trusted only through Keychain), and the system certificate store on Windows. A wrapped project that adds `certifi` (for example through `requests`) brings its own CA list back.

Packaged mode still sets a small runtime environment at launch time:

- `DJANGO_SETTINGS_MODULE=desktop_django_starter.settings.packaged`
- `DESKTOP_DJANGO_APP_DATA_DIR` for writable SQLite/app data
- `DESKTOP_DJANGO_BUNDLE_DIR` for bundle-relative assets
- `DESKTOP_DJANGO_HOST` and `DESKTOP_DJANGO_PORT` for localhost startup
- `DESKTOP_DJANGO_WORKER_QUEUES` selects the queues served by the worker and
  counted on quit. It defaults to `default`. Use comma-separated names or
  `*` for all queues on the default backend. Keep `default` in the list to
  serve the routine demo, and declare additional enqueue targets in Django's
  `TASKS["default"]["QUEUES"]`.
- `DESKTOP_DJANGO_APP_VERSION` for the version-isolated state directory (`state/<version>/`)
- `DESKTOP_DJANGO_AUTH_TOKEN` for the per-session shell-to-Django token; packaged settings refuse every request when it is missing, so a shell that forgets to pass it fails closed
- `PYTHONDONTWRITEBYTECODE=1` in the Electron and Tauri shells, so migrations, demo seeding, the server and the worker never write `__pycache__` files into the signed app bundle (that would break its code signature); staging ships precompiled bytecode instead
- `PYTHONUNBUFFERED=1`

Packaged settings create the app-data directory owner-only (`0700` on macOS and Linux), because it holds the SQLite database and the secret key. Django's request log redacts every token member in `/desktop-auth/bootstrap/?token=...` lines, including percent-encoded names and duplicate keys, so the Tauri and Positron bootstrap URL does not end up in terminal or system logs.

Shells do not inject a `DJANGO_SECRET_KEY`. Packaged settings generate one per install in the app-data directory (owner-only `secret_key` file) on first start and reuse it; an explicit `DJANGO_SECRET_KEY` environment variable still wins. See [`docs/release.md`](docs/release.md#django-secret-key-handling).

## What This Repo Should Eventually Provide

- A minimal Electron shell that starts Django locally
- A bundled Python runtime for packaged builds
- A tiny example Django app that still feels real, with a themed presentation layer (currently "Flying Stable") that can be replaced
- Clear extension points for replacing the example with your own Django project
- Cross-platform packaging guidance with Windows as a required proof point
- Plain GitHub Actions packaging and artifact download flow for macOS, Windows, and Linux, including env-driven signing/notarization scaffolding

## Production Gaps

- Electron has an implemented minimal connected updater path, and the repo now records a real signed/notarized macOS update from `0.1.2` to `0.1.4` that proved detection, download, restart/install, and `app.sqlite3` persistence, but a real Windows NSIS update dry run is still required before calling it production-ready.
- Tauri now has an experimental connected updater path, but it still needs a real hosted endpoint, signed updater artifacts, and live Windows validation before any stronger claim.
- Positron is manual-only for updates in this repo and still has no connected updater, hosted artifact lane, or checksum lane.
- GitHub Release publication for Electron is an explicit `desktop-packages.yml` workflow-dispatch option; normal workflow artifact promotion can still remain manual.
- Linux packaging still exists, but Linux signing and verification are not a baseline in this slice.
- Windows public-distribution hardening beyond optional signing inputs is still follow-on work.
- Tauri now has an experimental GitHub-hosted artifact workflow, but it still does not publish Releases, does not claim signing/notarization parity with Electron, and still needs real Windows install/run validation.
- Tauri and Positron use a bootstrap HttpOnly cookie for per-session shell-to-Django request authentication because their current public web view APIs do not expose Electron's exact external-localhost per-request header injection hook.
- Positron remains an experimental local shell path with no GitHub Actions artifact lane, no splashscreen-parity claim on macOS, and no Windows packaged parity claim in this slice.

CLI package maintainers: wheel and sdist builds require every file in
`cli/src/dds/asset_inventory.txt` to be staged by `just cli-sync-assets`.
`dds doctor` checks the same manifest after installation. Builds archive a
private snapshot taken under the asset sync lock.
`just cli-test` includes offline synthetic build and relocated-install probes.

Packaged state startup validates `state.json` and the direct database/media/cache
layout before reuse, before renaming a new stage and again after publication.
An invalid stage leaves the final version path free for retry. Completion and
stage-owner markers reject duplicate JSON members and nonfinite numbers at every
depth, including escaped duplicate names and exponent overflow. Ambiguous stage
ownership retains the whole stage for inspection with the app closed.
Incomplete restores stop with repair guidance and remain
untouched; only a marker with `copied_from: null` permits an absent first-use DB.
Symlink/reparse-point state roots and database leaves are refused. Media upgrades
copy only regular files/directories, with defaults of 100,000 entries and
2 GiB. Media depth defaults to 64 levels below the root and stays capped at 64
even with a higher override. Each file is bounded by its initial size.
Startup copies media before the SQLite backup and rechecks source media metadata
afterwards. Detected changes stop publication. Close the previous app and any
media writers before upgrading or retrying from the retained predecessor.
See [state recovery and limits](docs/release.md#upgrades-and-rollbacks).

State initialization holds a persistent OS lock across recovery and publication.
Next startup reclaims bounded, provably owned abandoned stages, preserving
ambiguous directories even when the retention warning cannot be logged.
Payload files and directories are flushed before the completion marker and
final rename. POSIX adds parent-directory sync; Windows
has file flushes and process-crash atomicity, with no portable power-loss
namespace guarantee. See the release guide before manually cleaning stages.

Windows backend startup requires successful admission to a kill-on-close Job
Object. Restricted hosts that refuse job creation, configuration or assignment
stop startup with `backend job admission failed`; Django is never run without
this ownership. Native Windows process-tree acceptance remains required.

On POSIX, Electron starts backends in dedicated process groups. The guard also
isolates direct invocations before Django runs. Normal shell shutdown closes the
stdin pipe and signals the owned group, and a leader that exits on its own has
the rest of its group killed at once; pipe loss after a shell crash kills the
guard's entire group, including descendants that ignore SIGTERM. This is forced
cleanup, not a task drain. Descendants that deliberately leave the group/session
are outside this contract. See the runtime architecture for acceptance commands.
