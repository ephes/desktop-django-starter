const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const SMOKE_PROFILE_PREFIX = "desktop-django-starter-smoke-";

function isSmokeTest(env = process.env) {
  return env.DESKTOP_DJANGO_SMOKE_TEST === "1";
}

function comparablePath(targetPath) {
  // macOS and Windows volumes are usually case-insensitive.
  return process.platform === "darwin" || process.platform === "win32"
    ? targetPath.toLowerCase()
    : targetPath;
}

function isSameOrInside(candidatePath, parentPath) {
  const relative = path.relative(comparablePath(parentPath), comparablePath(candidatePath));
  return relative === "" || (
    relative !== ".."
    && !relative.startsWith(`..${path.sep}`)
    && !path.isAbsolute(relative)
  );
}

// Resolve symlinks and junctions so aliases cannot hide an overlap. A path
// that does not exist yet resolves through its nearest existing ancestor.
function canonicalPath(targetPath) {
  const missingSegments = [];
  let current = path.resolve(targetPath);
  for (;;) {
    try {
      return path.join(fs.realpathSync.native(current), ...missingSegments.reverse());
    } catch (error) {
      if (error.code !== "ENOENT") {
        throw error;
      }
      const parent = path.dirname(current);
      if (parent === current) {
        throw error;
      }
      missingSegments.push(path.basename(current));
      current = parent;
    }
  }
}

function assertNoOverlap(profileDir, realUserDataDir) {
  const profile = canonicalPath(profileDir);
  const real = canonicalPath(realUserDataDir);
  if (isSameOrInside(profile, real) || isSameOrInside(real, profile)) {
    throw new Error(
      "DESKTOP_DJANGO_SMOKE_PROFILE_DIR must not overlap the real application data directory."
    );
  }
  return profile;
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
    // Never create the scratch directory inside the real profile.
    const parent = canonicalPath(tmpdir);
    if (isSameOrInside(parent, canonicalPath(realUserDataDir))) {
      throw new Error("The temporary directory must not be inside the real application data directory.");
    }
    return assertNoOverlap(
      fs.mkdtempSync(path.join(parent, SMOKE_PROFILE_PREFIX)),
      realUserDataDir
    );
  }

  if (!path.isAbsolute(requested)) {
    throw new Error("DESKTOP_DJANGO_SMOKE_PROFILE_DIR must be an absolute path.");
  }

  // An explicit profile must already exist: it is never created here, and its
  // fully resolved location is the one that is checked and used.
  let stats;
  try {
    stats = fs.statSync(requested);
  } catch (_error) {
    throw new Error("DESKTOP_DJANGO_SMOKE_PROFILE_DIR must name an existing directory.");
  }
  if (!stats.isDirectory()) {
    throw new Error("DESKTOP_DJANGO_SMOKE_PROFILE_DIR must name an existing directory.");
  }
  return assertNoOverlap(fs.realpathSync.native(requested), realUserDataDir);
}

module.exports = {
  SMOKE_PROFILE_PREFIX,
  isSmokeTest,
  resolveSmokeProfileDir
};
