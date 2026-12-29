# Changelog

## Unreleased

## CLI 0.1.9 - 2026-12-29

This releases the `desktop-django-starter` CLI on PyPI. The CLI ships the wrap
skill, the Electron files and the staging scripts from this repository, so new
wraps get the changes to them below. The most important one is the security
entry about private files in packages.

**Breaking:** `dds wrap --run` with Claude or Codex now needs a terminal, because
both ask for approval there. Scripts and CI jobs must add `--skip-approvals`, or
the run stops before launch. Use that option only in an isolated environment.

Apps that are already wrapped do not change by themselves. Replace
`stage-backend.cjs`, `project-files.cjs`, `electron-builder-config.cjs` and
`orphan-processes.cjs`, take over the changes in `main.js`, and raise Electron
to 45.8.2 in `package.json`. The entry about media needs a change in the app's
own runtime helper.

The app itself is not released with this version. Its next release from main
includes the changes in this section and in the one below.

- **Breaking for unattended runs:** keep the approval prompts of Claude and
  Codex in `dds wrap --run` and `scripts/wrap --run`. Both now start in your
  terminal and ask as set in their own configuration. Until now they ran without asking, and Codex without its
  sandbox. Scripts and other runs without a terminal now stop before launch.
  In an isolated environment, add `--skip-approvals` for the previous unattended
  behavior. Pi has no approval prompts and runs as before. Preflight shows which
  rule applies.

- Package the committed database and media of projects with `manage.py` at the
  repo root when they are wrapped with the experimental staged scaffold. The
  app started empty instead. Projects that are already wrapped need a new
  scaffold, or a copy step for `db.sqlite3` and `media` in `copyRequiredFiles()`
  of `electron/scripts/stage-backend.cjs`.

- Stop `scripts/wrap` when `git status` fails. It reported a clean working tree.

- Fix what a walk through the app as a user turned up:
  - Clicking "Save" again while the first click is still being saved no longer
    stores the pony twice or reports a conflict with your own change. "Release
    Pony" is sent only once as well.
  - My Ponies shows times in the time zone of the computer instead of UTC.
  - "Open App Data Folder" is hidden in a plain browser, where it did nothing.
  - "Start Routine" and "Clear Finished Routines" show a message when the
    request fails. "5s ago" no longer stays on the page for hours.
  - Pages no longer scroll sideways in narrow windows or with long names.
  - The release dialog keeps the keyboard focus inside and gives it back. Row
    actions, routine states and form errors have names for screen readers, and
    small text has more contrast.
  - The Quickstart names its prerequisites and starts with the clone.

- Update dependencies.

- Run the tests faster and make them depend less on the speed of the machine.
  They no longer wait for real shutdown and activity deadlines, reuse prepared
  databases and projects, and check limits by order and value instead of by
  elapsed time. They cover the same cases.

- Update Django to 6.1.4, Electron to 45.8.2 and the Python `semver` package to
  3.2.2 for security fixes, along with `sqlparse`, `soupsieve`, `cross-spawn`
  and the Rust crates `cookie`, `serde_json`, `url` and `zbus`.

- Point the update check of wrapped apps at their own GitHub repository. The
  builder config looked for the `origin` remote above the wrapped project, so a
  local build offered releases of this starter as updates. Apps that are already
  wrapped need the new `electron-builder-config.cjs`. GitHub Actions builds were
  not affected.

- Let the Electron smoke test fail. A startup error opened a dialog that waited
  for a click and then exited with status 0, and an HTTP 500 on the first page
  counted as success, as did a run while the app was already open. The smoke
  test now prints the reason and exits with status 1. Outside the smoke test,
  the app also exits with status 1 after a startup or backend failure.

- Keep `dds wrap --run` going when Claude reads a large image. Such an event
  exceeds the 1 MiB record limit and ended the run halfway. It is now skipped.

- List the starter-only startup steps and the update feed defaults in the wrap
  skill, so wrapped apps do not fail at startup on missing commands.

- Restart the Tauri app after it installed an update on macOS and Linux. It
  stayed open with a stopped backend. If the installation fails at that point,
  the app now exits after the error message.

- Start the Tauri CLI through Node.js instead of `tauri.cmd` and `npm.cmd`,
  which current Node.js versions refuse to run on Windows without a shell.

- Ship the Play font with the app instead of loading it from Google Fonts. Every
  page waited for that stylesheet, so a network that accepted the connection but
  never answered left the window empty for 30 seconds and kept Electron on its
  splash screen. Pages look the same and no longer contact Google. The font's
  license is in `fonts/OFL.txt` next to it.

- Security: keep private files out of packages. Staging copied everything under
  the source folders and built the wheel in the checkout, so a package built on
  a developer's machine could contain an ignored `.env`, `db.sqlite3`, `media/`
  or `local_settings.py`, and the staged scaffold made the local database the
  seed of every new install. Staging now takes only files that git tracks, plus
  new files that it does not ignore, reports what it left out, and stops
  without git or outside a repository. Files named `.env*`, `local_settings.py` or
  `secret_key`, SQLite databases and `media/` ship only in their committed version. The staged scaffold uses only committed
  seed data. Apps that are already wrapped need the new `stage-backend.cjs` and
  `project-files.cjs`; check packages built from a local checkout for these files.

- Security: close the same gap in the other local builds. Briefcase copied
  `src/` whole into the Positron app, including an ignored `.env`, database or
  uploads, and `just positron-build` kept the code of the previous build. Both
  Positron and `just build` now read the filtered copy that `just stage-sources`
  writes, and every Positron build replaces the packaged code. Tauri embeds only
  its two named pages instead of everything in `shells/tauri/src/`.
  `just cli-build` refuses files that the last commit does not contain. The CLI
  packages on PyPI up to 0.1.8 contain no such files. Check Positron apps built
  before this change.

- Keep the staged scaffold from breaking `urls.py` or `settings.py` when their
  imports span several lines or end in a comment.

- Copy the seed database of a wrapped app in one step. An interrupted first
  start left a truncated database that later starts took for complete.

- Show how long a running routine has been running, without the time it spent
  in the queue.

- Keep the user's media in wrapped apps. The staged scaffold and the wrap skill
  copied the seed media again on every start, which replaced files the user had
  changed and brought deleted ones back. The copy now only adds missing files
  and stops after it has completed once. Apps that are already wrapped need the
  same change in their runtime helper; the pattern is in the skill's `SKILL.md`.

- Stop asking about a running background task on every quit after one was
  interrupted. Startup recovery now also fails the interrupted queue entry.

- Run queued routines on the next start, as the quit prompt says, instead of
  marking them failed.

- Start Electron again after a crash when the environment sets a locale with
  other date formats, such as `LANG=de_DE.UTF-8`, on macOS and Linux. Startup
  stopped with "Backend recovery is unconfirmed".

- Ship complete, file-time-independent bytecode with the staged backend, so
  packaged Python processes no longer recompile their imports on every start.
  The Tauri shell now also sets `PYTHONDONTWRITEBYTECODE=1` in packaged mode.

- Import `settings` in the URLconf that the staged scaffold extends. Projects
  created with `startproject` failed with a `NameError` after Stage 1.

## CLI 0.1.8 - 2026-12-17 and earlier

- Release the `desktop-django-starter` CLI as `0.1.8` on PyPI, the first CLI
  release since `0.1.6`. It skips `0.1.7`, which is the app's security line.
  It includes stricter `dds wrap` preflight (Node.js version check,
  approved-model checks for Codex and Pi, Git probe and output-path checks),
  a full bundled-asset check in `dds doctor`, crash-safe config and asset
  publication, and the newer starter assets (per-version state, backend
  processes tied to the shell). The app version on main stays unchanged.

- Document the `0.1.7` security line, which is built from branch
  `security/emudhra-v0.1.6`, and that the next release from main needs a
  version above `0.1.7`.

- Remove `pip` and `ensurepip`, whose vendored CA bundles still trusted the
  compromised eMudhra roots, from the staged Python runtime, and fail staging
  if a package install brings them back. The packaged runtime now ships no CA
  bundle of its own; Python's default TLS verification uses the host's
  certificates (OpenSSL's default paths on macOS and Linux, the system store on
  Windows). Ported from the `0.1.7` security release (first built as
  `0.1.7-rc.1`).

- Run packaged Electron Python children with `PYTHONDONTWRITEBYTECODE=1`, so
  migrations, demo seeding, the server and the worker no longer write
  `__pycache__` into the signed app bundle and break its seal. Ported from the
  `0.1.7` security release (first built as `0.1.7-rc.1`).

- Bound Electron activity checks to a one-second elapsed deadline and 16 KiB of
  response bytes, rejecting non-200, truncated or malformed responses.

- Flush checksum publication receipts and distinguish an installed manifest
  with an undeliverable receipt from a publication with uncertain durability.

- Preserve checksum manifests changed during staging and serialize the final
  generation check and replacement across concurrent publishers. Destinations
  without directory lock support fail with a clear diagnostic.

- Write UTF-8 checksum manifests with LF line endings on every platform and
  refuse to publish partially written manifests.

- Verify the synced checksum stage before publishing the manifest and preserve
  any file that has replaced the staging entry during failure cleanup.

- Fail runtime materialization if a directory disappears during the copy walk
  after preflight.

- Preserve the runtime preflight error when closing a directory also fails and
  report the close failure alongside it.

- Report checksum directory close failures separately and preserve the
  successful publication receipt after a completed directory sync.

- Keep checksum staging, replacement and sync on the same destination directory
  where supported, and report when that directory moves during publication.

- Verify the wrapper wheel's `RECORD` inventory, hashes and byte lengths
  before replacing the local CLI distributions.

- Verify downloaded Electron and Tauri artifacts against their SHA-256
  manifests before replacing cached runs or selecting the latest local run.

- Keep the wrapper config write error when temporary-file cleanup also fails,
  and report the leftover temporary file path.

- Preserve the primary backend build error if scratch cleanup fails, and report
  the live backend when cleanup fails after promotion.

- Recover the previous staged backend before rebuilding after an interrupted
  promotion, and refuse concurrent publishers during cutover with a diagnostic
  that names the publisher claim.

- Reject duplicate expected Electron assets during hosted release verification.

- Sync checksum manifests before reporting success and report uncertain
  durability if the destination directory sync fails after replacement.

- Keep the previous CLI wheel and sdist until a new build passes archive checks.
  Validate the full source tar and its gzip trailer before replacing either artifact.

- Preserve the development database when running `just clean`.

- Recover local package lookup from a dangling or incomplete latest pointer.

- Find the highest complete numeric run ID when no latest pointer is available.

- Stage all Electron and Tauri artifacts before replacing a cached run.

- Report failed Electron and Tauri artifact downloads and keep the previous
  latest-run pointer on failure.

- Stop admitting Positron requests during shutdown and hold the profile lock
  through active WSGI responses and database cleanup.

- Bound SQLite waits in Positron's quit activity check and close the probe
  connection before continuing when the task database is locked.

- Stop packaged state startup before copying when equivalent prerelease
  spellings such as `0.2.0rc1` and `0.2.0-rc.1` are both the newest older
  state; the error lists both so they can be reconciled.

- Keep reclaiming owned abandoned state stages and syncing the state directory
  when logging the warning for a retained ambiguous stage fails.

- Use the published packaged secret key on first launch even if temporary-file
  cleanup and its warning both fail.

- Stop packaged state initialization before copying database or media when the
  stage ownership marker does not read back exactly as intended.

- Refresh active routines after observing queue results so polling shows new
  claims and omits routines that have since finished and been cleared. A
  routine that finishes during the poll stays visible in history.

- Index normalized backend result IDs so Clear Finished Routines can check
  for shared results across legacy UUID spellings with indexed batch lookups.

- Keep reconciling healthy routines when a stored queue result has a malformed
  status or argument container. Preserve running claims, including claims made
  while a poll is in progress.

- Check stored routine task paths, backends, and queues before loading results
  during polling so unrelated results cannot interrupt polling or supply a
  routine's completion payload.

- Stop `dds wrap` before launch when a file or dangling symlink occupies
  the `electron` output path, even with `--force`.

- Report Git probe launch failures in `dds wrap` preflight, even with `--force`.

- Reject Node runtime manifests that change between admission and reading.
  The startup error asks users to retry after staging completes.

- Reject malformed UTF-8 in Electron and shared Node runtime manifests.
  Both desktop shells require UTF-8 without a byte-order mark.

- Stop desktop startup with a clear recovery error when the routine database
  cannot be updated.

- Sync the packaged secret key's directory entry before use on macOS and Linux
  and keep the published key for retry if the directory sync fails.

- Prune nested tool caches and environments in the Python fallback for `just loc`.

- Include Rust sources in the Python fallback for `just loc`.

- Reject wrapper model values that cannot be saved as UTF-8 TOML before
  staging a config replacement. Existing defaults remain available.

- Derive both `just loc` tables from the same `cloc` scan.

- Keep routines completed during Clear Finished Routines and their queue results
  available for the next clear.

- Redirect to My Ponies after a successful create if counting pages for the
  numbered return link fails.

- Preserve the CLI asset publication result when explicit Windows unlock fails.
  Close the lock handle and report the unlock failure alongside that result.

- Refuse CLI asset recovery when the pending marker changes identity or length
  during admission, preserving the staged and previous generations.

- Use one Tauri artifact inventory for build reporting and smoke selection.
  Refuse to launch a smoke bundle whose generation changed before execution.

- Require an absolute `target_directory` in Cargo metadata before staging a
  Tauri build. A forwarded `--target-dir` still takes precedence.

- Fail Tauri packaged smoke when the executable's exit is observed at or after
  the monotonic runtime deadline.

- Bound Tauri build Cargo metadata discovery to 60 seconds by default and
  stop before staging when it times out.

- Retire the owned Tauri packaged-smoke process group when the build wrapper
  receives SIGINT or SIGTERM, then return the corresponding interrupt status.

- Validate the Cargo profile name before discovering Tauri build artifacts.

- Measure Tauri packaged-smoke process-group retirement on a monotonic clock.

- Report only new or changed Tauri build bundles and require a single changed
  NSIS installer for the Windows validation checklist.

- Treat wrapper config that disappears before opening as missing and report
  other read failures with the config path.

- Use an absolute `XDG_CONFIG_HOME` for wrapper config on Unix-like systems.
  Fall back to `~/.config/dds/config.toml` for unset, empty, or relative values.

- Cap packaged media migration at 64 directory levels below the media root.
  Deeper trees fail before publication and leave the predecessor available.

- Reject nonfinite numbers in packaged completion and stage-owner JSON markers,
  including nested metadata and exponent overflow.

- Refuse packaged startup when the secret key path is removed or replaced
  during admission. Concurrent first starts still use the published key.

- Preserve the original packaged secret key publication error when temporary
  cleanup also fails. Once a key is published, warn about failed cleanup and
  reuse the published key.

- Refuse Positron startup when the profile lock is not a direct regular file
  or its path changes during acquisition.

- Refuse Tauri packaged startup when the runtime manifest changes during the
  read. A changed manifest produces the existing error without legacy discovery.

- Show a restart dialog and exit when Positron loses its running local server.
  An intentional shutdown closes the listener quietly.

- Clean up the Positron listener and profile lock if the task worker cannot
  start its thread, and show a startup error.

- Release the Positron listener if WSGI setup fails after binding so teardown
  can finish and release the profile lock.

- Retry interrupted first-run demo seeding on the next Positron launch.
  The pending-seed marker is flushed to disk before migration creates the
  database. Existing profiles without a pending seed retain their data,
  including empty stables.

- Verify Node.js 22.12 or newer in `dds doctor` and `dds wrap` preflight
  before launching a wrapping harness. Report a warning in print-only mode.
  Never run a `node` resolved from the current directory or a relative PATH
  entry.

- Flag refused saved OpenAI models in `dds doctor` and show how to select
  an approved model.

- Resume a confirmed Electron quit only once. An app quit takes priority
  when a window close is also pending.

- Keep Electron open when the native quit confirmation fails. Log the error
  and let the user retry.

- Count only work on queues served by the shell worker when deciding whether
  to confirm a quit. Apply the new activity index with `just migrate` in
  development. Packaged shells migrate automatically.

- Recover abandoned demo routines during desktop shell startup after the
  previous worker has stopped. Django setup, management checks and standalone
  worker startup leave active routines alone.

- Reject saved and explicit unapproved OpenAI model selections before Codex
  or Pi launches. Report how to select an approved model.
  `dds init` re-prompts for an unapproved OpenAI model instead of saving or
  keeping it, and `scripts/wrap --run --agent pi` launches
  `openai-codex/gpt-6.2-sol`.

- Default the packaged Pi wrapper to `openai-codex/gpt-6.2-sol` and show that
  model in setup, help and preflight.

- Flush staged CLI assets and their replacement journal before moving the
  previous asset tree. Report when the platform lacks directory sync.

- Flush promoted or restored CLI asset paths before removing the publication
  journal. Retain the work directory until journal removal is durable.

- Restore the previous CLI asset tree when flushing its move into the
  recovery directory fails. Flush read-only staged asset copies on Windows.

- Keep release checksum write and replacement errors visible when staging-file
  cleanup also fails, and report the retained staging filename.

- Refuse to replace a release checksum manifest when an input artifact changes
  during hashing or before publication.

- Validate a new desktop state generation before and after publishing it. An
  invalid staged copy leaves the final version path free for a retry.

- Preserve SQLite backup errors during upgrade cleanup. Attempt to close both
  connections and report a close failure if the backup succeeded.

- Check source media across the SQLite backup during packaged upgrades. Refuse
  publication on detected drift and keep the predecessor available for retry.

- Refuse startup when a packaged secret key changes during reading. Repair
  POSIX key permissions on the verified descriptor after the stability check.

- Show native file-manager errors in the renderer when opening the app data
  folder fails.

- Cancel Electron readiness polling when the managed Django process exits and
  report its exit details through the startup error dialog.

- Clear Finished Routines also retires verified, exclusively owned terminal
  database queue results in the same batches as their routine history.

- Require a backend result to carry the routine's own ID before reconciling it.
  Stale references follow the missing-result recovery policy.

- Preserve the primary desktop state error when closing a guarded POSIX
  directory also fails. A standalone close failure still stops initialization.

- Recheck copied media files before completing the upgrade copy. Detected edits
  to earlier files refuse publication and preserve the predecessor for retry.

- Refuse desktop state publication when source media directory membership
  changes during copying. Preserve the predecessor for retry.

- Recheck the state root and inspected abandoned stage before detaching it for
  removal. Retain stages with uncertain identity for offline inspection and
  remove the empty retirement directory when detaching fails.

- Preserve the retryable routine queue response after rollback if diagnostics fail.
- Fail restored routines with unencodable results or results over 1024 UTF-8
  bytes. Other routines remain visible when polling.
- Restrict single-pony removal to the revision-checked POST form.
- Resume packaged Electron demo seeding after interrupted first-run migration.
  Leave existing and copied databases untouched.

- Abort desktop state upgrades after a short media write and retain the
  previous generation for retry.

- Close desktop state reader descriptors when stream construction fails and
  preserve the original startup error.

- Refuse CLI asset publication when a canonical file changes during staging,
  including same-size edits detected by comparing staged bytes with the
  sources, preserving the previous bundle.

- Recover interrupted CLI asset publication during the next sync or package
  build using the recorded generation under the asset lock.

- Normalize routine completion timestamps to UTC before writing so out-of-range
  payloads fail the affected routine and leave the status poll available.

- Log a safe startup warning when a database failure prevents abandoned-routine
  recovery. The missing routine table before migrations remains expected.

- Fence routine polling updates to the backend ID observed during lookup so
  stale outcomes cannot finalize rebound routines.

- Keep routine status polling available when a concurrently completed routine
  is cleared before reconciliation reloads it.

- Discard inherited Positron port, auth token and app version values so each
  launch uses its own settings and the normal version fallback.

- Validate the shared Python package files before Positron selects a source
  tree, so an incomplete bundle cannot shadow a valid development tree.

- Use the same bounded page numbers for pony form links and success redirects.
  Invalid return pages open the first page, and valid ones clamp to the current
  page count.

- Use a transactional SQLite inventory generation for Release All Ponies.
  List pages and clear confirmations no longer read every pony's content.

- Skip excluded directory trees before scanning them in the Python line counter.

- Prevent caches from reusing desktop quit activity responses.

- Read desktop quit activity from the task writer database when task writes are routed.

- Handle one Positron quit request at a time, starting before the activity check.

- Build CLI wheels and sdists from a snapshot of one validated asset
  generation, even when a concurrent sync publishes during archiving.

- Check the complete bundled asset inventory in `dds doctor` and report up to
  eight missing paths with the total count.

- Serialize CLI asset publication and placeholder capture across concurrent syncs
  with a persistent sibling lock.
- Keep the original CLI asset publication error when rollback or cleanup fails,
  with diagnostics for secondary failures and the retained recovery path.

- Bound local Tauri bundle discovery and report scans, and fingerprint runnable
  bundles incrementally from sorted metadata.

- Give Tauri build smoke execution and process cleanup separate deadlines so a
  timely exit can succeed after bounded cleanup.

- Admit native popup dispatch only for safe targets with exact Django-referrer
  evidence from a live trusted app window. Foreign/unknown/suppressed requesters
  cannot open the OS browser; every child window remains denied. Preserve the
  existing navigation, auth-header and IPC boundaries; extend the real iframe
  fixture to cover popup requester admission and trusted outbound links. Set
  `SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"` in base settings
  because Django's default `same-origin` empties the popup referrer Electron
  reports, which would refuse every trusted target-blank outbound link; the
  staged wrap scaffold adds the same setting when the wrapped settings define no
  referrer policy of their own.

- Install both Electron session permission handlers before loading the app. Deny
  renderer capabilities by default, including remote/unknown frames; document a
  narrow opt-in for reviewed capabilities of the live Django main frame. Add a
  real remote-iframe capability and auth-header fixture (`npm --prefix
  shells/electron run test:frames`).

- Add reversible SQLite indexes for active routine polling and bounded terminal
  history ordering, preserving reconciliation and the 100-row history policy.
  Match partial-index predicates in bound ORM queries to avoid full-history scans
  and sorting. Development checkouts need `just migrate`; packaged startup
  applies the migrations before serving.
- Filter shell background-work counts to READY/RUNNING before the existing
  single aggregate snapshot. Add a `tasks_demo`-owned backend status index via
  Django's public schema editor, pinned to django-tasks-db 0.13.0's schema,
  with data-preserving reversal and no dependency edits.

- Reject duplicate JSON member claims in bounded completion and stage-owner
  markers, including nested and escaped names. Retain ambiguous recovery stages
  for inspection and refuse ambiguous published state without modifying it.

- Refuse version-state publication when media file identity, size, mtime or ctime
  changes during copying. Bound reads by each initial file size and preserve the
  predecessor for a stable retry.

- Isolate POSIX backends in owned process groups and forcibly retire descendants
  on shell pipe loss. Electron closes stdin and signals the launch group on
  normal shutdown, and kills the rest of a group as soon as its leader exits
  (crash or one-shot end). Guard SIGTERM/SIGINT retirement lasts only until
  the Django command installs its own handlers, as db_worker does. Add real
  POSIX descendant cleanup and native Windows Job Object acceptance tests.

- Refuse Windows backend startup when required Job Object admission fails,
  and close newly created job handles on configuration or assignment failure.

- Send private/no-store cache policy on every shell-authenticated response and
  refusal, including HTML forms, task JSON and GET/HEAD errors. Development
  without shell authentication retains its existing non-bootstrap behavior.

- Redact every decoded bootstrap token query member from formatted request logs,
  including encoded names/paths, repeated leading slashes, members after a raw
  `#` or quote, duplicate keys and mapping-style log arguments. Unformattable records log their redacted template
  instead of raising.

- Confirm Release All Ponies against a signed whole-stable snapshot under SQLite's
  writer lock. Stale, missing or forged confirmations return 409 and preserve all
  current rows; the modal offers a reload before a fresh confirmation. The list
  page reads its count, rows and digest in one deferred read snapshot that never
  takes SQLite's writer lock.

- Persist the first-run decision when existing content suppresses demo seeding,
  so clearing a legacy stable stays empty after reopening. Failed seed batches
  still roll back completely and can be retried.

- Count queued/running backend work in one statement to avoid false idle reports.
- Read bounded backend traceback previews before reconciliation and publish only
  safe failure categories or known demo messages in routine pages and polls.

- Fence pony edits and releases with signed displayed content revisions, checking
  under SQLite's write lock. Conflicts preserve current data and edit input;
  the release modal offers a fresh confirmation instead of hiding the conflict.

- Paginate My Ponies in stable 20-row database pages and retain return navigation;
  modal and Release All navigation never land on a vanished page.
- Atomically limit active routines to 16 across desktop windows, returning a
  retryable refusal at capacity without orphan queue entries, shown on the page.

- Smoke only the uniquely changed Tauri bundle in the current Cargo target output,
  retaining stale/unrelated artifacts and refusing ambiguous builds. Non-triple
  directories in a shared target dir are skipped, and build output lists only
  bundles written by the current invocation.
- Bound packaged smoke execution and diagnostics, retiring its owned process group
  even when the smoke leader exits with surviving descendants.

- Harden Tauri manifest opening against symlink/FIFO substitution and validate the opened descriptor.
- Always close initialization lock descriptors after unlock failure, preserving primary errors;
  an exception the caller is merely handling no longer hides an unlock failure.

- Preflight all runtime pruning parents before deletion and refuse symlinked trees.
- Reject duplicate runtime-manifest members in Node and Tauri before interpreter selection.

- Bound Electron recovery process tools and revalidate observed backend process
  identity before orphan termination and escalation.
- Preserve unreadable or invalid session markers and refuse backend startup;
  failed update handoffs now leave a clear restart-required state.
- Read session markers through bounded regular-file descriptors and mark sessions
  clean only after both managed children have confirmed exit.
- Publish session markers using exclusively owned private temporaries; refuse
  startup and retain dirty recovery evidence when orphan cleanup is unknown.
- Windows orphan inventory and termination read PowerShell output as UTF-8, so
  non-ASCII command lines (such as user profile paths) still pass the identity
  recheck, and termination waits up to 5 s for several inventory rounds.
