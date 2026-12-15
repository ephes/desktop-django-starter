# Changelog

This file starts with the `0.1.7` security line, built from the `v0.1.6`
release source on branch `security/emudhra-v0.1.6`. Earlier releases are
described in the GitHub releases and [`docs/release.md`](docs/release.md).

## Unreleased

## 0.1.7 — eMudhra CA security release

Security-only rebuild of `v0.1.6` (`ab18d68`). No application, model,
migration, template, task or user-data change. Same source as the
`0.1.7-rc.1` candidate (built from `70cb901`, signed, notarized and installed
on studio and atlas on December 15, 2026) apart from the version number,
documentation and the CLI test isolation fix below.

- CLI tests no longer read or write the real user config directories, so they
  pass on Windows hosts with an existing config (test-only change).

### Changes since 0.1.6 (first built and verified as 0.1.7-rc.1)

- Electron 40.8.5 → 44.9.1 (certificate SPKI blocklisting in Chromium and
  Node), electron-updater 6.8.9, `global-agent` 4 override (backports of
  `9b498b0` and `05a6ee8`).
- electron-builder 26.18.0 instead of the planned 26.15.3: on the current
  `macos-latest` (macOS 26) runners, 26.15.3 fails code signing because it
  passes the certificate password instead of the temporary keychain password to
  `security set-key-partition-list`; 26.18.0 fixes that. Build tooling only:
  the shipped production npm tree (electron-updater and its dependencies) is
  unchanged. Electron 44 needs
  macOS 13 or newer and ships 64-bit builds only.
- Bundled Python pinned to 3.14.8. The staged runtime no longer contains
  `pip` or `ensurepip`, whose vendored CA bundles still trusted eMudhra; the
  stager fails if any installer remains.
- Staging installs only the frozen, hash-checked runtime dependencies from
  `uv.lock` (Django 6.0.3, django-tasks 0.12.0, django-tasks-db 0.12.0,
  django-browser-reload 1.21.0, asgiref 3.11.1, django-stubs-ext 6.0.2,
  sqlparse 0.5.5, typing-extensions 4.15.0, plus tzdata 2025.3 on Windows
  only) and the app wheel without dependency resolution.
- Packaged Python children run with `PYTHONDONTWRITEBYTECODE=1`, so they no
  longer write `__pycache__` into the signed bundle and break its seal.
- Smoke runs use a fresh scratch profile, hidden windows, a 120-second
  deadline and exit 0 only after an HTTP 200 main-page load; quitting a smoke
  run also stops an in-flight migration or demo seed. The real app data is
  never used.
- Checksum manifest hardening (backport of `1b95f38`) and the development
  lock's certifi 2026.10.19 (backport of `82a9b9d`).
- Known exclusion: the redirect/preload-origin hardening from `a233c00` is not
  part of this candidate.
