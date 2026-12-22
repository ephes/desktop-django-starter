# Release and Update Guide

This starter now includes the packaging scaffolding needed to make signing, notarization, a minimal Electron connected updater, an experimental Tauri connected updater, and manual updates explicit without turning the repository into a full production release system.

## Unreleased

- Preserve the retryable routine queue response after rollback if diagnostics fail.
- Fail restored routines with unencodable results or results over 1024 UTF-8
  bytes. Other routines remain visible when polling.
- Restrict single-pony removal to the revision-checked POST form.
- Packaged Electron resumes a pending first-run pony seed after interruption.
  Existing databases without a pending seed and copied databases stay untouched.

- Shell responses now use `Cache-Control: private, no-store` for application
  content and refusals as well as bootstrap. The updated distribution also
  redacts encoded/duplicate bootstrap credentials in request logs; older cached
  responses and navigation history are not retroactively removed.

- Bundled interpreter admission now validates schema-v1 manifests, portable
  runtime-relative paths, regular executable files and resolved containment in
  Electron/shared helpers and Tauri. Corrupt or future manifests fail closed;
  only an absent manifest permits legacy discovery.
- Runtime materialization preflights cycles, external directory links and
  expanded work before copying, including the initial runtime staging copy.
  Copy/publication errors retain priority over cleanup failures; diagnostics
  distinguish a committed replacement and preserve a failed rollback original.

- Electron update prompts retain one attempt through download approval. Retired
  responses cannot start downloads; install prompting, backend shutdown and
  restart share one owner. Later or preparation failure permits retry.

- First-run demo seeding claims its unique marker before reading content, so
  concurrent SQLite development command callers serialize without read-lock
  upgrades. Failed seeds roll back both marker and ponies; existing user rows
  and previously seeded empty stables remain untouched. Existing rows now also
  commit the decision marker, keeping legacy stables empty after a later clear.
- Task pages and polling show all active routines plus the latest 100
  completions, using bulk database-backend lookups for active rows. Older history
  stays stored until explicitly cleared; no automatic retention or pagination.

- Add isolated CLI doctor regression matrices for relocated resources, missing
  required/optional tools and wrapper configuration advice. Setup attention
  remains advisory when core checks pass; doctor performs no setup writes.
  Doctor now checks every required file from the bundled build manifest and
  lists up to eight missing paths.

- CLI wheel and sdist builds now reject every missing canonical staged file,
  including required paths replaced by directories. Offline synthetic wheel
  installation tests cover asset inclusion, relocated prompts and doctor.
  Wheel and sdist builds copy one validated asset generation under the sync lock
  and archive it from a private snapshot.

- Positron icon generation preflights tools and renders all platform outputs
  before publication, with rollback for ordinary filesystem failures. Unique
  temporary iconsets protect caller-owned directories and overlapping renders;
  final publication remains serial. Empty/missing renderer outputs fail.

- Prompt-only CLI tests cover relocated paths and read-only operation without
  tools/config. Similar starter names are preserved; missing, unreadable or
  invalid UTF-8 prompt templates now produce a CLI error. Discovery regressions
  protect excluded trees, sorted multiple roots and launch blocking on failure.

- Release verification now has offline action-gate regression tests and a
  30-second deadline per `gh` command, with concise failures and no edit retry.
- Every expected hosted Electron asset must occur once and have a positive integer byte size
  before verification or explicit draft publication can pass.
- Checksum generation requires every supplied `--glob` to match a regular file;
  missing patterns fail before hashing or replacing a previous manifest.
  Tauri signature patterns are required when `TAURI_SIGNING_PRIVATE_KEY` is
  set and use the explicit `--optional-glob` flag only for unsigned builds;
  Electron Linux requires no separate blockmap file.

- CSRF-enforcing integration tests cover CRUD and task mutations with both
  shell credential modes. Shell authentication and Django CSRF checks remain
  separate requirements; this adds regression coverage, not a new auth flow.
- Credential-bearing desktop auth bootstrap responses now send
  `Cache-Control: private, no-store` and `Referrer-Policy: no-referrer` on
  success and failure. Adoption requires an updated desktop distribution;
  no host deployment is needed.

## 0.1.7 Security Line

`0.1.7` is a security-only rebuild of the `v0.1.6` source for the eMudhra CA
compromise. It is built from branch `security/emudhra-v0.1.6` and tagged
`v0.1.7` there, not on main. The `CHANGELOG.md` and `docs/release.md` at that
tag record the candidate (`0.1.7-rc.1`) and the final build. Main carries ports
of its packaging fixes (see `CHANGELOG.md`).

`0.1.7` keeps the `v0.1.6` data layout: its database is
`<app-data>/app.sqlite3`, outside any `state/<version>/` directory. On a
machine where no build from main has run before, upgrading to a main release
therefore takes the pre-versioning import path described in
{ref}`upgrades-and-rollbacks`. If a versioned build from main already ran
there, its `state/<version>/` directory wins over the root database (see that
section), and changes made later in `0.1.7` stay in `app.sqlite3`. The next
release built from main must use a version above `0.1.7` (main still says
`0.1.6` in `shells/electron/package.json`), or the updater does not offer it
to installed `0.1.7` apps.

## Packaging Workflow

Three packaging paths are intentionally supported:

- local packaging with `just package-dist` or `just package-dist-dir`
- Electron GitHub Actions packaging with `.github/workflows/desktop-packages.yml`
- Tauri GitHub Actions packaging with `.github/workflows/tauri-packages.yml`

The repo now also includes one narrower Tauri-only local packaging command:

- `just tauri-build` for a local host bundle, defaulting to `dmg` on macOS, `nsis` on Windows, and `appimage` on Linux

The repo also includes one narrower Positron-only local packaging command:

- `just positron-package-dmg` for a local macOS DMG built with Briefcase ad-hoc signing

Local packaging remains usable when no release credentials are configured. In that case, the build should still complete, but the resulting installer is expected to be unsigned and, on macOS, not notarized.

The Electron GitHub Actions workflow uses the same `electron-builder` config and only turns on signing/notarization when the relevant secrets are present. It also generates Electron updater metadata and can publish the Electron artifacts to a draft GitHub Release when the manual `publish_release` workflow input is set to `true`. This keeps the starter teachable while still making the public-distribution requirements concrete.

Electron packaging keeps an explicit `files` allowlist for shell-local main-process helpers under `shells/electron/scripts/`. When `main.js` starts requiring a new helper, add that file to the builder config in the same change or the packaged app will fail at startup even if local development still works.

The Tauri GitHub workflow is intentionally narrower than the Electron lane:

- there is now a dedicated Tauri GitHub packaging workflow at `.github/workflows/tauri-packages.yml`
- it uses the official-style `tauri-action` flow in build-only mode, rather than publishing a GitHub Release
- it uploads per-platform Tauri installer artifacts, updater payloads, `.sig` files, and per-platform checksum manifests
- it is still experimental and is not a release-parity path
- it now consumes Tauri updater signing and runtime config when those env vars are present, but it still does not publish releases or claim signing/notarization parity with Electron
- Tauri-served shell assets now use a minimal CSP for the local splash/bootstrap surface only; the localhost-served Django UI is not presented here as a hardened release renderer
- the Windows claim is limited to a prepared, CI-built NSIS installer path plus a required manual Windows validation path
- the current Windows bundle config keeps Tauri's default `downloadBootstrapper` WebView2 installer behavior rather than switching to `offlineInstaller`

Positron is explicitly out of that release lane as well:

- there is no dedicated Positron GitHub packaging workflow
- there is no Positron checksum-artifact lane
- local Positron bundles are for experiment validation, not release parity
- local macOS packaging currently depends on Briefcase ad-hoc signing
- Positron updates are manual-only for now, using local installer replacement rather than any connected updater
- Briefcase development refresh commands are not treated here as an end-user auto-update path
- Positron is not a release-parity path in this slice
- Windows packaged proof for Positron is still deferred

Current output artifacts:

- macOS: DMG (`desktop-django-starter-macos-<version>-<arch>.dmg`) plus an Electron updater ZIP artifact
- Windows: NSIS installer (`desktop-django-starter-windows-<version>-<arch>.exe`)
- Linux: AppImage (`desktop-django-starter-linux-<version>-<arch>.AppImage`)

Current checksum artifacts:

- macOS: `desktop-django-starter-macos-sha256.txt`, containing SHA-256 lines for the DMG, updater ZIP, updater metadata, and blockmap upload set
- Windows: `desktop-django-starter-windows-sha256.txt`, containing SHA-256 lines for the NSIS `.exe`, updater metadata, and blockmap upload set
- Linux: `desktop-django-starter-linux-sha256.txt`, containing SHA-256 lines for the AppImage and updater metadata (blockmap data is embedded in the AppImage)
- Tauri macOS: `desktop-django-starter-tauri-macos-sha256.txt`, containing SHA-256 lines for the DMG plus `.app.tar.gz` updater payload and optional `.sig` files
- Tauri Windows: `desktop-django-starter-tauri-windows-sha256.txt`, containing SHA-256 lines for the NSIS `.exe` plus optional `.sig` files
- Tauri Linux: `desktop-django-starter-tauri-linux-sha256.txt`, containing SHA-256 lines for the AppImage plus optional `.sig` files

Linux output remains available for parity, but Linux signing and Linux verification are not baseline requirements in this slice.

## Runtime Staging and Manifest Safety

Runtime pruning preflights the runtime root, `bin`, `lib`, versioned stdlib
and `lib-dynload` directories before removing anything. Symlinked or non-directory
parents are refused; use an exclusively owned staging tree with no concurrent
writers. Interpreter symlinks within the runtime remain supported.
Both Node and Tauri reject duplicate JSON object members anywhere in the bounded
schema-v1 manifest, including escaped duplicate keys and extension objects.
Repair ambiguous manifests before retrying; they never enable legacy discovery.
Tauri opens manifests with no-follow/nonblocking flags on Unix and opens reparse
points themselves on Windows, then checks the opened bounded regular descriptor.
Unix also compares the admitted device/inode; Windows refuses reparse attributes
and changed creation/write/size metadata. Unsafe or substituted manifests fail
closed before reading; packaged Windows validation remains platform-local.

Initialization always attempts to close its lock descriptor, including when
explicit unlock fails. An initialization error remains the primary error;
secondary unlock/close failures are logged. With no prior error in the locked
body (an exception the caller is merely handling does not count), unlock failure
is reported to the caller after the close attempt.

## Tauri Local Bundle Scope

The experimental Tauri shell under `shells/tauri/` can build a local host bundle through `just tauri-build`. The wrapper now defaults to one host-native experiment target: `dmg` on macOS, `nsis` on Windows, and `appimage` on Linux.

That path intentionally stays narrower than Electron:

- it reuses the shared `.stage/backend` payload as bundled resources
- it now pairs with `.github/workflows/tauri-packages.yml`, which builds hosted artifacts from the same shell tree
- `tauri.conf.json` now enables `bundle.createUpdaterArtifacts`, while the local wrapper adds `--no-sign` automatically when `TAURI_SIGNING_PRIVATE_KEY` is absent so ordinary unsigned local builds still work
- `tauri.conf.json` also keeps a placeholder `plugins.updater` block because the Tauri bundler requires it once updater artifacts are enabled; the real endpoint list and public key still come from environment-driven updater defaults
- packaged update checks use `tauri-plugin-updater` and stay disabled unless `DESKTOP_DJANGO_TAURI_UPDATE_ENDPOINTS` plus `DESKTOP_DJANGO_TAURI_UPDATE_PUBLIC_KEY` are available at build time or runtime
- it does not yet add signing automation, notarization scaffolding, or GitHub Release publication
- it now applies a minimal CSP to Tauri-served shell assets such as the local splash window, without claiming production-hardening for the Django pages served over localhost
- on Windows, the current scope is limited to generating the local NSIS installer path; install/run still needs a real live Windows machine test
- the current `tauri.conf.json` makes `downloadBootstrapper` explicit for WebView2 installation, matching Tauri's default Windows installer behavior
- the build wrapper prints the Windows NSIS validation checklist when exactly one NSIS installer changed. Multiple changed NSIS installers fail the build wrapper. Follow the checklist on a real Windows machine
- it should still be described as experimental artifact scope rather than release parity

## Tauri GitHub Workflow Scope

The dedicated Tauri workflow under `.github/workflows/tauri-packages.yml` follows the official Tauri GitHub pipeline shape closely:

- it uses `tauri-apps/tauri-action@v1`
- it sets `projectPath: shells/tauri` because the Tauri app is not at repo root
- it runs in build-only mode by omitting `tagName`, `releaseName`, and `releaseId`
- it stages `.stage/backend` before bundling so the hosted build uses the same packaged-runtime contract as local Tauri packaging
- it uploads explicit workflow artifacts and checksum manifests instead of publishing a GitHub Release
- it passes `--no-sign` automatically when `TAURI_SIGNING_PRIVATE_KEY` is absent, so the workflow can stay usable for unsigned artifact builds
- when `TAURI_SIGNING_PRIVATE_KEY`, `DESKTOP_DJANGO_TAURI_UPDATE_PUBLIC_KEY`, and `DESKTOP_DJANGO_TAURI_UPDATE_ENDPOINTS` are present, the packaged app is built with updater defaults and the workflow upload includes signed updater payloads

Current hosted bundle targets:

- macOS: DMG
- Windows: NSIS `.exe`
- Linux: AppImage

Current workflow boundaries:

- the workflow is artifact-only and does not publish releases
- it is intentionally narrower than the Electron lane's signing/notarization posture
- it should not be read as proof that Windows installer install/run behavior has been validated end to end
- the workflow now uploads Tauri updater payloads alongside the installer output, but it does not generate or host a final public HTTPS manifest for you
- the Windows NSIS artifacts currently rely on Tauri's default `downloadBootstrapper` WebView2 behavior, so they are not the repo's offline-ready installer story
- the Linux AppImage job currently sets `NO_STRIP=true` as a workflow-level workaround for the current upstream `linuxdeploy` strip failure on hosted Ubuntu runners
- the staged bundled Python runtime now prunes unused Tk/IDLE pieces before packaging so hosted AppImage builds do not have to resolve Tcl/Tk GUI dependencies the starter does not use
- the staged runtime also drops `pip` and `ensurepip` (with their vendored CA bundles), and staging fails if a package install brings them back; packaged Python ships no CA bundle of its own and its default TLS verification uses the host's certificates (OpenSSL's default paths on macOS and Linux, the system store on Windows)

Windows NSIS validation checklist:

1. Run `just tauri-build` on a Windows machine and note the generated `.exe` path under `shells/tauri/src-tauri/target/release/bundle/nsis/`.
2. Install that NSIS artifact on the same or another clean Windows machine.
3. Launch the installed app and confirm the splash appears before the localhost Django UI loads.
4. Confirm startup does not depend on a system Python install and that the staged bundled runtime is the interpreter actually used.
5. Confirm app shutdown stops both Django and `db_worker`; for Electron on Windows the current implementation uses explicit forced process-tree termination via `taskkill /t /f`, not a graceful drain.
6. Confirm per-user writable state survives relaunches under the Windows app-data directory.

## Positron Local Bundle Scope

The experimental Positron shell under `shells/positron/` can build a local macOS app bundle through `just positron-build` and package a local DMG through `just positron-package-dmg`.

That path intentionally stays narrower than Electron:

- it uses Briefcase rather than the shared staged-backend subprocess contract
- it does not participate in `.github/workflows/desktop-packages.yml`
- it does not add checksum uploads, signing automation, or notarization scaffolding
- `just positron-package-dmg` currently relies on Briefcase ad-hoc signing, so the resulting app is suitable only for the machine that built it
- splashscreen parity is intentionally not required on macOS for this shell
- it is not a release-parity path in this slice
- it should be described as local-only experiment scope until a dedicated release lane exists

Current Positron update strategy:

- manual-only for now
- current artifact: the local macOS DMG produced by `just positron-package-dmg`
- current operator flow: on a macOS machine with the local Briefcase prerequisites, build a newer DMG, quit the installed Positron app, then replace it manually from that DMG
- current trust boundary: because the DMG is built with Briefcase ad-hoc signing, this is a local validation flow rather than a hosted end-user distribution lane
- current missing infrastructure: no GitHub Actions packaging workflow, no hosted artifact download path, no checksum manifest, no GitHub release publication flow, and no Windows packaged install/run proof
- connected auto-update would only be justified after that release infrastructure exists; this repo does not present `briefcase update` or other developer-side refresh commands as an app updater

## macOS Signing and Notarization Inputs

The Electron builder config now enables hardened runtime and points at explicit entitlements files under `shells/electron/signing/`.

macOS code-signing inputs:

- `CSC_LINK` or `CSC_NAME`
- `CSC_KEY_PASSWORD` when the certificate export requires one

Recommended macOS notarization inputs:

- `APPLE_API_KEY`
- `APPLE_API_KEY_ID`
- `APPLE_API_ISSUER`

For local packaging, `APPLE_API_KEY` should be the filesystem path to the App Store Connect `.p8` key file.

In GitHub Actions, the `APPLE_API_KEY` secret should contain the raw `.p8` contents. The workflow writes that secret to a temporary file and then exports `APPLE_API_KEY` as the path that `electron-builder` expects.

Alternative notarization credential sets are also supported by the current config when a team prefers them:

- `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD`, and `APPLE_TEAM_ID`
- `APPLE_KEYCHAIN_PROFILE`, optionally with `APPLE_KEYCHAIN`

If none of those complete credential sets are present, macOS notarization stays off and the build remains usable for local teaching or internal dry runs.

## Windows Signing Inputs

Windows signing is intentionally optional in this starter.

Baseline certificate inputs:

- `WIN_CSC_LINK`
- `WIN_CSC_KEY_PASSWORD`

Optional metadata or certificate-selection inputs that the starter now passes through when present:

- `WINDOWS_SIGNING_PUBLISHER`
- `WIN_SIGN_CERT_SUBJECT_NAME`
- `WIN_SIGN_CERT_SHA1`
- `WIN_SIGN_TIMESTAMP_URL`
- `WIN_SIGN_TIMESTAMP_RFC3161_URL`

This is enough for a typical starter-level secret-driven signing path without committing the repo to a specific EV-token workflow, self-hosted runner setup, or enterprise release pipeline.

## GitHub Actions Signed Binary Release Setup

This section explains how to provision the GitHub Actions secrets used by `.github/workflows/desktop-packages.yml` for signed binary releases.

Repository secrets for this repo live at:

- `https://github.com/ephes/desktop-django-starter/settings/secrets/actions`

Add the secrets as GitHub Actions repository secrets, not environment secrets, because the current workflow reads them directly as `secrets.*`.

### macOS

The macOS Electron lane needs two credential groups:

- a Developer ID Application signing certificate for `CSC_LINK` plus `CSC_KEY_PASSWORD`
- an App Store Connect Team API key for `APPLE_API_KEY`, `APPLE_API_KEY_ID`, and `APPLE_API_ISSUER`

#### 1. Create the certificate signing request on a Mac

1. Open Keychain Access with Spotlight, or launch it directly from `/System/Applications/Utilities/Keychain Access.app`.
2. In the menu bar, choose `Keychain Access` -> `Certificate Assistant` -> `Request a Certificate From a Certificate Authority...`.
3. Fill the dialog as follows:
   - `User Email Address`: your Apple Developer account email
   - `Common Name`: any descriptive label, such as `desktop-django-starter release signing`
   - `CA Email Address`: leave this blank
   - choose `Saved to disk`
4. Save the generated `.certSigningRequest` file somewhere you can upload from later.

This repo does not use the email-submission path from Keychain Access. The CSR is uploaded manually in the Apple Developer portal.

#### 2. Create the Developer ID Application certificate

1. Open the Apple Developer certificates page:
   - `https://developer.apple.com/account/resources/certificates/add`
2. Sign in with the Apple Developer account that owns the team used for release signing.
3. Choose `Developer ID Application`.
4. Continue to the intermediary choice screen.
5. Select `G2 Sub-CA (Xcode 11.4.1 or later)`.
6. Upload the `.certSigningRequest` file from the previous step.
7. Finish the flow and download the resulting `.cer` certificate file.

#### 3. Import and export the signing certificate as `.p12`

1. Double-click the downloaded `.cer` file on the same Mac that created the CSR so it imports into Keychain Access.
2. Re-open Keychain Access and search for `Developer ID Application`.
3. Confirm the imported certificate has a private key attached under the certificate entry.
4. Select the certificate entry and export it as `.p12`.
5. Choose an export password for the `.p12` file.

The private key must be present. If the certificate imports without a matching private key, the CSR was created on a different machine or in a different keychain and the export will not work for GitHub Actions signing.

#### 4. Convert the `.p12` into GitHub Actions secrets

1. Base64-encode the exported `.p12` file on the Mac that exported it:

   ```bash
   base64 -i /path/to/developer-id-application.p12 | pbcopy
   ```

2. Open the repository secrets page:
   - `https://github.com/ephes/desktop-django-starter/settings/secrets/actions`
3. Add these repository secrets:
   - `CSC_LINK`: the base64-encoded `.p12` contents
   - `CSC_KEY_PASSWORD`: the password you set when exporting the `.p12`

`CSC_NAME` remains optional in this repo. The GitHub Actions flow works with `CSC_LINK` plus `CSC_KEY_PASSWORD` and does not require `CSC_NAME`.

#### 5. Create the App Store Connect Team API key for notarization

1. Open App Store Connect:
   - `https://appstoreconnect.apple.com/`
2. Navigate to:
   - `Users and Access` -> `Integrations` -> `App Store Connect API`
   - direct URL: `https://appstoreconnect.apple.com/access/integrations/api`
3. Stay on the `Team Keys` area. This repo should use a Team key, not an Individual key.
4. Create a new Team key with role `App Manager`.
5. Download the `.p8` key file immediately. Apple only allows the download once.
6. Record these values from the same page:
   - `Key ID`
   - `Issuer ID`

#### 6. Add the notarization secrets to GitHub

Open the repository secrets page again:

- `https://github.com/ephes/desktop-django-starter/settings/secrets/actions`

Add these repository secrets:

- `APPLE_API_KEY`: the raw contents of the downloaded `.p8` file, including the `BEGIN PRIVATE KEY` and `END PRIVATE KEY` lines
- `APPLE_API_KEY_ID`: the App Store Connect API Key ID
- `APPLE_API_ISSUER`: the App Store Connect Team Issuer ID

Important repo-specific detail:

- for local packaging, `APPLE_API_KEY` is expected to be a filesystem path to the `.p8` file
- in GitHub Actions for this repo, `APPLE_API_KEY` must be the raw `.p8` file contents because the workflow writes that secret into a temporary file before invoking `electron-builder`

#### 7. Trigger the signed GitHub Actions release

Once those repository secrets are set, run the Electron packaging workflow with release publication enabled:

```bash
gh workflow run desktop-packages.yml --ref <branch> -f publish_release=true
```

Then confirm the macOS job shows all of the following:

- `Prepare macOS notarization API key` succeeded
- `Build packaged desktop artifact` succeeded
- `signing` logged a `Developer ID Application` identity
- `notarization successful` appears in the macOS job log
- the resulting release contains:
  - `desktop-django-starter-macos-<version>-<arch>.dmg`
  - `desktop-django-starter-macos-<version>-<arch>.zip`
  - `latest-mac.yml`
  - macOS blockmap files

The workflow creates a GitHub Release draft when `publish_release=true`. Electron updater checks still require you to publish that release afterward because draft releases are not visible to updater clients.

Do not publish the draft as soon as the first platform finishes. Wait for the whole workflow run to complete, then verify that the draft release contains the full hosted Electron asset set:

```bash
just github-release-verify v<version>
```

Verification is read-only by default. Each `gh` view or edit command has a
30-second timeout. Launch, timeout, invalid UTF-8/JSON/schema, and command failures
return nonzero with concise diagnostics (command stderr detail is limited to 800
characters). A failed edit is reported as an uncertain outcome and is never
retried automatically; verify the release state before trying again. Offline
regression tests inject synthetic subprocess responses for these paths and the
publication gate; they never contact GitHub or edit a release.

That helper allows unrelated assets and requires exactly one copy of each
expected asset below, with a positive integer byte
size, reporting missing names separately from empty or invalid sizes:

- macOS DMG, updater ZIP, `latest-mac.yml`, and macOS blockmaps
- Windows NSIS `.exe`, `latest.yml`, and the Windows blockmap
- Linux AppImage and `latest-linux.yml`

Once the verification passes, publish the draft release with:

```bash
just github-release-publish v<version>
```

If the draft release is incomplete, leave it unpublished. Recover by downloading the successful run artifacts with `just github-package-download <run-id>` and then upload the missing files with `gh release upload v<version> ... --clobber` before you publish the release.

#### 8. Download and install a specific macOS release

After the release is published, download the exact DMG you want to test.

Release-specific note:

- published `v0.1.4` predates the first-run `seed_demo_content` behavior, so a truly fresh `v0.1.4` install can still open with an empty "My Ponies" list
- first-run starter-pony seeding begins in `v0.1.5`

Browser path:

1. Open the published release page, for example:
   - `https://github.com/ephes/desktop-django-starter/releases/tag/v0.1.0`
2. Download the matching macOS DMG asset:
   - `desktop-django-starter-macos-<version>-<arch>.dmg`

GitHub CLI path:

```bash
mkdir -p ~/Downloads/desktop-django-starter-<version>
gh release download v<version> \
  -R ephes/desktop-django-starter \
  -p 'desktop-django-starter-macos-<version>-<arch>.dmg' \
  -D ~/Downloads/desktop-django-starter-<version>
```

Optional checksum verification before install:

```bash
shasum -a 256 ~/Downloads/desktop-django-starter-<version>/desktop-django-starter-macos-<version>-<arch>.dmg
```

Compare that digest with the corresponding line in the checksum manifest from the same workflow run.

To install the downloaded release on macOS:

1. Double-click the downloaded DMG.
2. Drag `Desktop Django Starter.app` into `Applications`.
3. Eject the DMG.
4. Launch the app from `Applications`.

#### 9. Run the macOS updater dry run

Use a real two-version sequence. For example:

- install `v0.1.0`
- publish `v0.1.1`
- run the updater from the installed `v0.1.0` app

Recommended operator flow:

1. Install the older published version from its DMG.
2. Launch it once and create visible test data in the app.
3. Confirm the packaged user-data directory exists:

   ```bash
   ls -lah ~/Library/Application\ Support/desktop-django-starter-electron
   ```

4. Confirm `app.sqlite3` exists in that directory.
5. Build and publish the newer signed/notarized GitHub release with `publish_release=true`.
6. Publish the resulting GitHub Release so it is no longer draft.
7. Re-open the installed older app.
8. Use `Help` -> `Check for Updates...`.
9. Confirm this sequence in the packaged app:
   - update detected
   - download prompt appears
   - download completes
   - restart/install prompt appears
   - the app restarts into the newer version
10. After restart, confirm the previously created records are still present.
11. Re-check the user-data directory and confirm `app.sqlite3` is still there.

What counts as a successful macOS updater validation in this repo:

- a signed/notarized older app was installed from a published release
- `Help` -> `Check for Updates...` detected the newer published release
- the app downloaded and installed the update
- the app restarted into the newer version
- the per-user app-data directory survived the update
- `app.sqlite3` survived the update

What does not count:

- unsigned local packaging
- a draft GitHub Release
- artifact generation without a packaged install/update run
- a run that shows crash dialogs during the update handoff without confirming the install completed cleanly

### Windows

### Linux

## Checksum Files and Minimal Release Promotion

Every explicit `--glob` passed to `scripts/write-checksums.py` must match at least
one regular file (a symlink to a regular file counts). Missing patterns or patterns
matching only directories fail before hashing or writing; all missing patterns
are named in the error. Use `--optional-glob` only for files that may be absent,
such as Tauri signatures in unsigned builds. The Tauri workflow passes the
signature pattern as a required `--glob` whenever `TAURI_SIGNING_PRIVATE_KEY` is
configured, so a signed build without its `.sig` fails. At least one required `--glob`
remains mandatory. Optional files share all input safety checks and deduplication
with required files. Overlapping patterns still hash each artifact once.

Checksum manifest input safety: `scripts/write-checksums.py` rejects inputs that
resolve to the output manifest, including symlink and hard-link aliases. Exclude
the manifest from rerun globs. Artifact basenames must be unique across all input
directories and cannot contain newlines, carriage returns, or backslashes. The basename-only format
remains compatible with downloaded platform artifact sets. All hashes are computed
from regular-file handles, reading at most the size recorded at open. The helper
checks for changes to each open file and verifies that each input path, including
any symlink used in the manifest, still identifies the hashed generation before
replacing the manifest. Keep build outputs stable until this step completes. A
detected change or hash failure preserves an existing manifest.
Existing manifest permissions and output symlinks are preserved; new manifests use the process umask.
Manifests use UTF-8 bytes with LF line endings on every platform. A short write
to the staging file aborts publication and preserves the existing manifest.
The helper flushes and syncs the staged manifest, then checks that the staging
path still names the synced file generation immediately before replacement. If
the stage has changed, the existing manifest is preserved. Failure cleanup only
removes the staging entry if it still names the file created by the helper.
Before cutover, the helper takes a nonblocking lock for the destination
directory and checks that the output still has the same generation it had
before staging. A changed output or busy lock aborts publication. Retry after
the other publisher finishes if you still intend to replace its manifest.
On POSIX the destination directory must support `flock`. On mounts that reject
it (for example some NFS, CIFS or FUSE mounts) the helper exits nonzero with a
diagnostic and keeps the existing manifest. Write the manifest to a local
directory and copy it afterwards.
On Windows, keep the persistent `.checksum-publication.lock` file in the
destination directory and exclude it from manifest inputs.
On POSIX with descriptor-relative replacement, staging, replacement and directory sync
all use the same open destination directory. Where descriptor-relative
replacement is unavailable, the helper checks the directory identity around
the path-based replacement. Windows syncs the manifest file before replacement.
If the destination directory changes, the helper exits nonzero. When replacement
already ran, look for the new manifest in the original directory. If directory
sync fails after replacement, the helper reports uncertain durability and exits
with status `1`. A directory change after replacement also returns `1`, even
when the diagnostic stream is unavailable. A failure closing the directory
descriptor produces a separate warning and preserves the publication outcome.
After successful publication, the helper flushes the success receipt to stdout.
Exit status `3` means the manifest was installed and the success receipt could
not be delivered. The helper also reports this on stderr when available.
If staging or replacement fails, that error remains the primary failure.
If cleanup also fails, a separate diagnostic names the staging file left in
the manifest's destination directory.


The Electron packaging workflow now uploads two artifact groups per platform:

- the installer plus updater artifact upload (`desktop-django-starter-macos`, `desktop-django-starter-windows`, or `desktop-django-starter-linux`)
- the matching checksum upload (`desktop-django-starter-macos-checksums`, `desktop-django-starter-windows-checksums`, or `desktop-django-starter-linux-checksums`)

The Electron artifact upload includes the primary installer plus the updater metadata files generated by `electron-builder`:

- macOS: the DMG, updater ZIP, `latest-mac.yml`, and blockmap files
- Windows: the NSIS `.exe`, `latest.yml`, and blockmap files
- Linux: the AppImage and `latest-linux.yml` (blockmap data is embedded in the AppImage)

The Tauri workflow uses the same checksum pattern:

- `desktop-django-starter-tauri-macos` plus `desktop-django-starter-tauri-macos-checksums`
- `desktop-django-starter-tauri-windows` plus `desktop-django-starter-tauri-windows-checksums`
- `desktop-django-starter-tauri-linux` plus `desktop-django-starter-tauri-linux-checksums`

The Electron and Tauri download recipes stage all uploads and verify each
platform's SHA-256 manifest before replacing the cached run. Each manifest
entry must match one file by basename within that platform, including files in
nested Tauri directories. A failed download or verification leaves the
previous run and latest pointer in place.

The local latest-path helpers check the symlink first and the text receipt next.
If neither points to a complete run, they choose the highest complete numeric
run ID. Lookup uses the same checksum verification and skips runs with
missing, ambiguous, or mismatched artifacts.

Each checksum file is a plain-text SHA-256 manifest with one line per packaged installer, updater artifact, or metadata file:

```text
<sha256>  <artifact filename>
```

That format is intentional: it is easy to move through email, ticketing systems, internal package portals, or offline media without introducing starter-specific tooling.

For connected manual promotion, the minimal operator flow is:

1. download the installer artifact and the matching `*-sha256.txt` artifact from the successful GitHub Actions run
2. verify the downloaded installer against the checksum file before publishing it onward
3. promote both files together into the next release channel, such as a GitHub Release draft, internal package portal, or shared download location
4. tell users or administrators to install from that promoted location

Simple verification commands:

- macOS: `shasum -a 256 desktop-django-starter-macos-<version>-<arch>.dmg`
- Windows PowerShell: `Get-FileHash .\desktop-django-starter-windows-<version>-<arch>.exe -Algorithm SHA256`

Compare the resulting digest with the line in the matching `*-sha256.txt` file. Manual promotion remains available even when the optional Electron GitHub Release publication path is not used.

## Connected Release and Update Story

Electron now includes a minimal connected updater path. Tauri now includes an experimental connected updater path.

Electron packages use `electron-updater` and an `electron-builder` publish config. By default, the GitHub update feed is resolved from the build context: `DESKTOP_DJANGO_UPDATE_GITHUB_OWNER` plus `DESKTOP_DJANGO_UPDATE_GITHUB_REPO` override everything, otherwise the builder uses `GITHUB_REPOSITORY` in GitHub Actions, then falls back to the local `origin` Git remote. `DESKTOP_DJANGO_UPDATE_URL` remains available for a generic HTTPS feed.

The packaged Electron app exposes the user action as `Help > Check for Updates...`. Update checks stay in the Electron main process; no Django localhost endpoint and no broader preload bridge is added. The app prompts before downloading an available update, prompts again before restart/install, and stops the supervised Django plus `db_worker` processes before handing off to `autoUpdater.quitAndInstall()`.

The `.github/workflows/desktop-packages.yml` workflow always uploads updater metadata with the normal artifacts. When manually triggered with `publish_release=true`, it also runs `electron-builder --publish always` so the artifacts and `latest*.yml` metadata can be published to a draft GitHub Release. When `publish_release=false`, the workflow remains an artifact-only packaging run.

Important GitHub Releases constraint:

- Electron updater checks only see published GitHub releases. A draft release is useful for staging or review, but `Help > Check for Updates...` will not discover it until the release is published.

For connected Electron auto-update validation:

1. build a signed/notarized macOS artifact set and a signed Windows NSIS artifact set from GitHub Actions
2. trigger the workflow with `publish_release=true`, then publish the resulting GitHub Release so the updater metadata is visible to clients, or publish the same artifact set to the configured generic feed
3. install an older packaged app on the target platform
4. use `Help > Check for Updates...` to confirm the app detects, downloads, and restarts into the newer version
5. confirm the SQLite app-data directory and `app.sqlite3` survive the update

That validation is required before strengthening the release-readiness claim beyond "minimal connected updater path."

Current Electron proof boundary:

- the updater implementation, metadata generation, and optional GitHub Release publication path are in place
- this repo now records a real signed/notarized macOS packaged update dry run performed on April 12, 2026, from installed `0.1.2` to published `v0.1.4`
- that macOS run proved detection, download, restart/install, and `app.sqlite3` persistence on a real packaged install
- this repo still does not record a real Windows NSIS update dry run from published updater metadata
- Electron should therefore be described as having an implemented minimal connected updater path, not a release-validated updater lane
- do not close `BL-008` in [`backlog.md`](backlog.md) until the Windows NSIS run also proves detection, download, restart/install, and `app.sqlite3` persistence

Tauri packages use `tauri-plugin-updater`. This repo keeps the updater transport outside Django: the packaged Tauri app checks its configured HTTPS endpoint after the first main-window load and prompts before it downloads or installs a newer signed payload.

Tauri updater configuration inputs:

- `DESKTOP_DJANGO_TAURI_UPDATE_ENDPOINTS`: one or more comma-separated or newline-separated HTTPS endpoints for the updater manifest
- `DESKTOP_DJANGO_TAURI_UPDATE_PUBLIC_KEY`: the Minisign public key that matches the private key used to sign updater payloads
- `TAURI_SIGNING_PRIVATE_KEY`: the private key used during packaging to sign updater payloads
- `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`: optional password for that private key

The packaged app can read the endpoint list and public key from build-time environment variables or runtime environment overrides. This keeps the default starter repo honest: there is no baked-in public production feed, but the updater path is real once an operator supplies one.

The Tauri workflow now uploads the updater payloads needed by the plugin:

- macOS: the `.app.tar.gz` updater payload plus `.sig`, alongside the DMG
- Windows: the NSIS `.exe` plus `.sig`
- Linux: the AppImage plus `.sig`

The workflow does not publish a GitHub Release or host a final HTTPS manifest. You still need to promote those files into a connected channel such as your own static HTTPS host or a published GitHub Release asset set, then point `DESKTOP_DJANGO_TAURI_UPDATE_ENDPOINTS` at the corresponding manifest URL.

For connected Tauri auto-update validation:

1. build a packaged artifact set with `TAURI_SIGNING_PRIVATE_KEY`, `DESKTOP_DJANGO_TAURI_UPDATE_PUBLIC_KEY`, and `DESKTOP_DJANGO_TAURI_UPDATE_ENDPOINTS` configured
2. host the updater payload plus `.sig` files behind the configured HTTPS manifest endpoint
3. install an older packaged Tauri app that was built with the same updater public key and endpoint defaults
4. launch the app, let the first packaged main-window load complete, and confirm the updater prompt appears for the newer version
5. accept the install and confirm the app hands off cleanly to the update flow without leaving Django or `db_worker` behind
6. confirm the SQLite app-data directory and `app.sqlite3` survive the update

That validation is required before strengthening the Tauri release-readiness claim beyond "experimental connected updater path."

Connected manual installation is still supported:

1. build the installer in GitHub Actions or locally on the target platform
2. verify the installer against the matching workflow checksum file
3. promote the resulting DMG or `.exe` plus its `*-sha256.txt` file into your normal release channel
4. have the user or administrator download, verify, and run the newer installer manually

Positron is intentionally outside that connected-manual lane today. Its current update story is local manual replacement only: build a newer macOS DMG locally, then replace the installed app from that DMG on the same machine. There is no hosted Positron artifact set or checksum file to promote through the Electron or Tauri release flows described above.

## Air-Gapped and Manual Installs

For air-gapped or tightly controlled environments, the update model is still manual:

- transfer the installer artifact and its matching `*-sha256.txt` file through the approved offline channel
- verify version and integrity before installation
- run the installer on the destination machine

The artifact to transfer is the same installer a connected user would install:

- macOS: the DMG
- Windows: the NSIS `.exe`

The checksum file should travel with that installer:

- macOS: `desktop-django-starter-macos-sha256.txt`
- Windows: `desktop-django-starter-windows-sha256.txt`

Suggested offline/manual flow:

1. copy the installer and checksum file from the successful packaging run onto the approved transfer media
2. move both files through the offline approval path
3. on the receiving side, run the same checksum command used for connected promotion and compare it to the transferred checksum file
4. install only after the digest matches and the version is the one you intend to promote

The starter does not build a separate offline-update mechanism or background service. Manual installer replacement remains the air-gapped baseline by design.

Windows-specific note:

- the starter currently outputs an NSIS installer, not an MSI
- that keeps the example minimal, but teams with stricter enterprise deployment needs should expect additional follow-on work

## What Survives Reinstall or Update

Packaged mode keeps writable state outside the app bundle.

Electron sets `DESKTOP_DJANGO_APP_DATA_DIR` from `app.getPath("userData")` and `DESKTOP_DJANGO_APP_VERSION` from `app.getVersion()`. Packaged Django settings store each app version's database, media and file cache in its own directory: `state/<version>/app.sqlite3`, `state/<version>/media/`, `state/<version>/cache/`.

For the current Electron shell, that `userData` path resolves to `~/Library/Application Support/desktop-django-starter-electron` on macOS because the shell package name is `desktop-django-starter-electron`. The in-app `Open App Data Folder` action is the most reliable way to confirm the live path for an installed build.

The packaged SQLite config is intentionally stronger than the repo-default development database setup: it keeps the single writable app-data database file, sets `transaction_mode=IMMEDIATE`, raises the timeout to 20 seconds, and initializes SQLite with `PRAGMA journal_mode=WAL;`, `PRAGMA synchronous=NORMAL;`, plus modest cache and mmap settings that fit a small teaching starter.

That means a normal reinstall or manual update should replace the installed application files while leaving user data in place, including:

- the per-version state directories under `state/`, with their SQLite databases and media
- the per-install Django secret key at `secret_key`
- the shell session file `desktop-shell-session.json` (an app key and a running flag used to clean up after crashes)

(upgrades-and-rollbacks)=
### Upgrades and rollbacks

- **Upgrade:** the first start of a new version finds no `state/<new version>/`, copies the newest older version's state (SQLite backup API, plus `media/`; the cache is not copied), renames the copy into place, and only then runs `migrate` on it. User data carries forward; the older directory stays exactly as that version left it.
- **From a pre-versioning release:** the old `<app-data>/app.sqlite3` is copied the same way and left in place, so going back to such a release still finds its database.
- **Rollback:** an older version reopens its own `state/<old version>/` with the data and schema it had. Changes made while the newer version ran are not carried back; that is the price of never running old code against new migrations. If the older version never ran on this machine, it starts empty (state from newer versions is never imported) and logs a warning.
- **Version ordering:** release and prerelease versions use SemVer (`rc.2` before `rc.10`, candidates before stable). Positron also accepts canonical Python `X.Y.ZaN`, `X.Y.ZbN`, `X.Y.ZrcN`, mapped to SemVer `alpha.N`, `beta.N`, `rc.N` precedence while keeping original directory names. Python dev/post/epoch forms are unsupported. Equivalent spellings are not predecessors. If several equivalent spellings (for example `0.2.0rc1` and `0.2.0-rc.1`) share the highest older precedence, startup lists them and stops before copying anything: while the app is closed, back up those directories, reconcile them into one and remove the others, then retry. The same applies to older directories that differ only in SemVer build metadata (`+...`). Equivalent spellings below a unique newer predecessor are ignored. Unsupported current or candidate versions stop startup with a diagnostic. Check the build version or move an unsupported directory aside while the app is closed, keeping a backup. The `unversioned` build/local fallback has no release ordering and only imports legacy root state.
- **Source reads:** the SQLite backup source opens read-only using an escaped file URI. A missing or invalid source stops initialization, removes only unpublished staging, and never creates an empty replacement source. Restore the previous database from backup before retrying. WAL-backed databases remain supported, including escaped local and Windows UNC paths. A crashed non-WAL database with a hot rollback journal cannot be recovered through the read-only source connection: with all app processes closed, back up the source and journal, recover it using SQLite tooling, then retry startup.
- **Backup recovery:** SQLite backup has a total 30-second monotonic startup budget, including lock waits and copying. On expiry, startup stops and removes only unpublished staging. Close other app processes and retry. A database too large or slow to copy within this budget needs support to increase `BACKUP_TIMEOUT_SECONDS` in the build before retrying. If closing either SQLite connection also fails, startup still reports the backup error. A close failure after a successful backup also stops startup. Keep the previous state for retry and rollback.

- **Disk use:** old state directories are kept and not pruned automatically. Removing `state/<version>/` for versions you will not roll back to is safe while the app is closed.
- `state/<version>/state.json` records when the directory was created and what it was copied from.

## What a local build packages

A build from a developer checkout packages the files git tracks plus new files
it does not ignore. `.env*`, `local_settings.py`, `secret_key`, SQLite and `media/` files come from the last commit,
not from the working tree. It lists everything else it left out on stderr. Read that
list before distributing: a file the app needs must be committed, and build
output such as compiled frontend assets must not be ignored. Staging stops when
git is missing or the project is not in a repository.

This covers Electron, Tauri, Positron and `just build`. `just cli-build` is
stricter: it fails when the CLI package contains a file that
the last commit does not contain.

## Recovering a local backend rebuild

A staging build keeps the last successful `.stage/backend` until its replacement
has copied sources, installed the bundled Python/packages, collected static
files and passed structural validation. Builds use private build-only app data;
`.stage/runtime-data` and unrelated `.stage` entries survive failed and successful
rebuilds. Run staging with the packaged-like app closed, and run one build at a
time. Recovery and publication share a short publisher claim in
`.stage/.backend-publisher-*`. A live or inaccessible claim owner causes staging
to exit with a busy diagnostic that names the claim. Retry after that process
exits. A claim left by a killed run whose PID now belongs to an unrelated
process stays busy; remove that claim directory once the PID is confirmed not
to be a staging run.
Publication briefly moves the old backend to the reserved
`.stage/.backend-previous` directory. If replacement fails, the helper tries to
restore it immediately. If staging stops during cutover or rollback fails, the
next invocation restores the saved backend before building when `.stage/backend`
is missing. When the live backend already exists, the saved copy is retired.
An interrupted build can also leave a private `.backend-build-*` directory.
Keep `.stage/.backend-previous` in place for recovery.
If private staging cleanup fails after a build error, the original exit code
and diagnostic are preserved and a second message names the staging directory.
If cleanup alone fails after promotion, the command exits nonzero and reports
the live backend and the staging directory. The success message follows
successful cleanup.

Symlink materialization copies the target and preserves its mode in a private
sibling entry before replacing the link. Copy or chmod failure leaves the
original link and target intact; broken links still produce an error. Failed
replacement restores the original link, and a rollback failure reports the
retained link path for manual restoration.

## Django Secret Key Handling

Release artifacts do not contain a Django `SECRET_KEY`, and none of the shells inject one. On first start, the packaged settings generate a random key (`secrets.token_urlsafe(50)`) and store it as `secret_key` in the per-user app-data directory, created owner-only (`0600` on macOS and Linux; on Windows the file relies on the per-user app-data directory ACLs). Later starts reuse that file, so sessions and CSRF tokens stay valid across relaunches, updates, and reinstalls, while two installs never share a key.

- Setting `DJANGO_SECRET_KEY` in the environment still overrides the file, for example for managed deployments.
- Deleting `secret_key` (or the whole app-data directory) generates a new key on the next start and signs out existing sessions.
- Existing keys must be regular files of at most 4096 ASCII bytes. Final symlinks (including dangling ones), Windows reparse points, directories, FIFOs and oversized files stop startup with a configuration error before reading. POSIX keys must belong to the current user and permissions are tightened on the open descriptor; Windows opens the entry itself and relies on per-user app-data ACLs. Replace an unsafe entry with an owned regular key file, or remove only that entry to generate a new key and sign out existing sessions.
- An empty or non-ASCII `secret_key` file stops startup with `ImproperlyConfigured` instead of silently replacing the key; delete it to regenerate.
- On macOS and Linux, startup syncs the app-data directory before using the
  key. A sync failure stops that launch and leaves any linked `secret_key`
  in place. The next launch retries the sync and reuses the same key.
- On first start, startup reports a key write or publication failure as the
  primary error and attaches any temporary-file cleanup failure as a note.
  After publication and any required sync succeed, startup attempts to warn
  if cleanup fails and reads the published key even if the warning fails.
  With the app closed, remove any leftover `.secret_key.<id>.tmp` entry while
  keeping `secret_key` for future launches.
- Startup refuses a short read or a change in the open key's identity, size
  or timestamps during the read, while allowing the first-start creator to
  remove its temporary hard link. Before accepting the key, startup checks
  that `secret_key` still names the file it read. A removed or replaced entry
  stops that launch. Finish key maintenance with the app closed before retrying.
- Builds made before this change shipped a shared, public fallback key. Upgrading such an install generates a new per-install key once, which signs users out of the local app a single time.
- The build-time `stage-backend` step still uses a stage-only placeholder key for `collectstatic` and similar commands, so staging never writes a `secret_key` file into build output.

Local state is only lost if the user or administrator explicitly removes the app-data directory, or if a future installer is configured to wipe that directory.

## Production Gaps

This slice is intentionally incomplete in a few areas:

- no default hosted Tauri updater manifest or release-publication path, and no Positron hosted artifact or connected updater feed
- no always-on signed-release publication workflow; Electron GitHub Release publication is an explicit manual workflow-dispatch option
- Electron updater readiness now has recorded macOS proof from installed `0.1.2` to published `v0.1.4`, but it still needs a real Windows NSIS update dry run that proves detection, download, restart/install, and `app.sqlite3` persistence before being called production-ready
- Electron now adds a per-session shell-to-Django auth token for the localhost request channel through exact-origin header injection, but this is still a starter-level baseline rather than a full production localhost-hardening story
- Tauri and Positron now add comparable per-session shell-to-Django request authentication through a Django bootstrap URL that sets an HttpOnly same-origin cookie, because their current public web view APIs do not expose Electron's external-localhost per-request header injection hook
- Electron on Windows currently relies on explicit forced child-process tree termination via `taskkill /t /f`, which is acceptable for this starter slice but is not equivalent to graceful drain or broader production orphan-control work
- no Linux signing baseline and no Linux verification expectation for this slice
- no opinionated Windows EV-token or self-hosted-runner guidance
- no release promotion workflow beyond uploading GitHub Actions artifacts and their checksum manifests

## Unreleased: state initialization

### Restored state admission and media limits

A reopened version must have a valid `state.json` for that exact version and
regular direct `media/` and `cache/` directories. Copies require `app.sqlite3`;
only an originally empty marker (`copied_from: null`) allows it to be absent
before migrations. Do not delete a DB from an empty-origin generation expecting
startup to detect that loss: retain whole-generation backups. Markers from the
existing format remain supported; no silent marker synthesis is performed.

Only the selected predecessor (the newest older version directory with a
database) is validated before copying. Unselected older generations, directories
without a database and stray plain files in the state root do not block upgrades;
symlinks and reparse points there are still refused.

On a state repair error, close all app processes, back up the entire affected
generation, then restore a complete generation from a trusted backup. Do not
invent a completion marker for a partial restore. Check root/version paths,
DB/sidecars and media for symlinks, reparse points, special files and hard links;
replace them with owned direct entries. No automatic replacement discards the
failed restore. The Windows fallback relies on per-user ACLs and checks names
and identities; hostile concurrent changes by the same account are unsupported.

Media upgrade limits default to 100,000 entries (files plus directories),
2 GiB of source bytes and 64 directory levels below the media root.
Set `DESKTOP_DJANGO_MEDIA_MAX_ENTRIES` and `DESKTOP_DJANGO_MEDIA_MAX_BYTES` to
positive integers to change those limits before launching.
`DESKTOP_DJANGO_MEDIA_MAX_DEPTH` also accepts a positive integer, with values
above 64 capped at 64. A deeper tree must be flattened while the app is closed
before retrying. Limits apply per attempt. All media symlinks,
including internal links, are refused. A refusal retains the predecessor and
removes unpublished staging; repair the synthetic/imported tree or adjust the
budget with enough free disk space, then retry. Each file is read only to its
initial size. A short destination write stops the upgrade and retains the
predecessor for retry. Detected identity, size, mtime or ctime changes during
copying also refuse publication, including same-size in-place edits. Startup
copies media before taking the SQLite backup and checks source files and
directories again afterwards, including whether a previously absent legacy
media directory appeared. Detected drift stops publication and retains the
previous state. These checks rely on filesystem metadata. Close the previous
app and any external media writers to keep the source quiescent before upgrading
or retrying. Cache is never imported.

### Interrupted upgrade recovery and durability

Startup holds `state/.initialize.lock` for at most 30 seconds while waiting for
another initializer; on timeout, close other app processes and retry. Never
remove this persistent lock file to break a live lock. This lock covers state
preparation, not concurrent migrations: keep shell single-instance protection.

Killed initializers leave private `.dds-stage-<uuid>` directories. The next
startup, under the same OS lock, reclaims only stages with an exact valid
`.stage-owner.json`, a direct owned tree and known top-level contents. Discovery
is limited to 1024 root entries and 16 candidate stages; each cleanup is limited
to 100,016 entries and 65 levels. Larger trees (including stages produced using
raised media budgets), unknown contents, links or missing/invalid owner records
remain for inspection. Duplicate JSON members in owner or completion markers
are invalid, even if their values agree or names use JSON escapes; nested
objects are checked too. Both markers reject `NaN`, `Infinity`, `-Infinity` and
exponents that overflow to infinity, including in nested metadata. Completion
markers can include ordinary JSON metadata. Ambiguous owner claims retain the
entire stage.
Recovery rechecks the state root and stage identities before detaching the stage
into a private `.dds-retired-<uuid>` directory and verifies its identity again
before removal. A failure before detaching removes the empty retirement
directory. A replacement or interrupted retirement can leave bytes under either
hidden directory name. Inspect these directories offline before cleanup.
Ambiguous completion markers stop reuse or import and leave the published
generation untouched. Back up and inspect these records with all app processes
closed; do not discard an earlier claim merely because a later claim looks valid.
Warnings report bounded categories/counts. Old hidden
stage names are preserved because their ownership cannot be proven. A kill
before the owner record is complete can likewise leave an ambiguous stage.

For manual recovery, close **all** app processes, back up the affected state root,
and inspect hidden directories. Remove only confirmed abandoned staging copies;
keep every published `state/<version>/`, unrelated hidden directories and the
persistent lock. A missing/partial final version needs the complete-restore
procedure above. A scan-budget error requires reducing confirmed abandoned
entries offline before retrying. No PID age or filename alone authorizes cleanup.

Before publication the initializer flushes the backup database, media files and
owner record, syncs directories, then writes/flushes `state.json`. It validates
the staged marker and layout for the intended version before renaming the stage
and validates the published generation again after rename and sync. A failed
staged validation keeps the predecessor and leaves the final version path free
for retry. POSIX syncs the parent after rename. macOS also requests full file flushes.
A reported post-rename sync failure means the new complete generation is already
visible but power-loss durability is uncertain: retain both generations, inspect
and retry startup; do not overwrite the new version with its predecessor merely
because retirement/sync failed. Normal next startup validates the visible state.

The tests establish process-kill/restart outcomes with real temporary SQLite/WAL
and media, plus injected filesystem failures. They cannot prove power-loss
behavior on every device. Windows has file flushes and complete-directory rename
for process-crash recovery, but no portable parent-directory sync in this code;
power-loss persistence of the rename is not promised. Filesystems/devices may
also weaken POSIX guarantees. Runtime SQLite `synchronous=NORMAL` remains
unchanged: these barriers cover initialization, not subsequent application writes.

### Required Windows backend ownership

A host that refuses the backend kill-on-close Job Object cannot start the
backend. `backend job admission failed` means creation, configuration or
assignment was denied; check host job restrictions before retrying. There is no
unowned fallback. Fault-injection tests are portable, but a real Windows
process-tree cleanup test is still required before accepting a packaged build.

POSIX packaged acceptance must also verify descendant cleanup, not just the
backend leader: `uv run pytest tests/test_desktop_process_guard.py -v` and
`npm --prefix shells/electron test` exercise real owned processes with synthetic
data. `just packaged-smoke` exercises the bundled runtime. On native Windows run
`uv run pytest tests/test_desktop_process_guard.py -k windows_owned_child_cleanup -v`
for real Job Object pipe-loss and crash cleanup; POSIX skips are not acceptance.
Descendants that explicitly escape their inherited group/job are outside scope.
