const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const SMOKE_PROFILE_PREFIX = "desktop-django-starter-smoke-";

function isSmokeTest(env = process.env) {
  return env.DESKTOP_DJANGO_SMOKE_TEST === "1";
}

function isSameOrInside(candidatePath, parentPath) {
  const relative = path.relative(path.resolve(parentPath), path.resolve(candidatePath));
  return relative === "" || (!relative.startsWith("..") && !path.isAbsolute(relative));
}

// Smoke runs must never touch the real per-user app data (database, single
// instance lock, Chromium session). Resolve a scratch profile before Electron
// takes the single-instance lock or reads any user data.
function resolveSmokeProfileDir({
  env = process.env,
  realUserDataDir,
  tmpdir = os.tmpdir()
} = {}) {
  if (!realUserDataDir) {
    throw new Error("The real user-data directory is required to isolate a smoke profile.");
  }

  const requested = env.DESKTOP_DJANGO_SMOKE_PROFILE_DIR;
  if (!requested) {
    return fs.mkdtempSync(path.join(tmpdir, SMOKE_PROFILE_PREFIX));
  }

  if (!path.isAbsolute(requested)) {
    throw new Error("DESKTOP_DJANGO_SMOKE_PROFILE_DIR must be an absolute path.");
  }

  const resolved = path.resolve(requested);
  if (isSameOrInside(resolved, realUserDataDir) || isSameOrInside(realUserDataDir, resolved)) {
    throw new Error(
      "DESKTOP_DJANGO_SMOKE_PROFILE_DIR must not overlap the real application data directory."
    );
  }

  fs.mkdirSync(resolved, { recursive: true });
  return resolved;
}

module.exports = {
  SMOKE_PROFILE_PREFIX,
  isSmokeTest,
  resolveSmokeProfileDir
};
