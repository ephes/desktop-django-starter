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

// Smoke runs must never touch the real per-user app data (database, single
// instance lock, Chromium session). Every smoke run gets a fresh, empty scratch
// profile, created before Electron takes the single-instance lock or reads any
// user data. The directory is kept afterwards so its state can be inspected.
function resolveSmokeProfileDir({ realUserDataDir, tmpdir = os.tmpdir() } = {}) {
  if (!realUserDataDir) {
    throw new Error("The real user-data directory is required to isolate a smoke profile.");
  }

  const parent = canonicalPath(tmpdir);
  const real = canonicalPath(realUserDataDir);
  if (isSameOrInside(parent, real)) {
    throw new Error("The temporary directory must not be inside the real application data directory.");
  }

  return fs.realpathSync.native(fs.mkdtempSync(path.join(parent, SMOKE_PROFILE_PREFIX)));
}

module.exports = {
  SMOKE_PROFILE_PREFIX,
  isSmokeTest,
  resolveSmokeProfileDir
};
