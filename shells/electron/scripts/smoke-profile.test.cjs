const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");

const {
  SMOKE_PROFILE_PREFIX,
  isSmokeTest,
  resolveSmokeProfileDir
} = require("./smoke-profile.cjs");

function makeTempRoot() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "dds-smoke-profile-test-"));
}

function linkDir(target, link, t) {
  try {
    fs.symlinkSync(target, link, process.platform === "win32" ? "junction" : "dir");
    return true;
  } catch (error) {
    t.skip(`cannot create directory links here: ${error.message}`);
    return false;
  }
}

test("isSmokeTest only accepts the explicit smoke flag", () => {
  assert.equal(isSmokeTest({ DESKTOP_DJANGO_SMOKE_TEST: "1" }), true);
  assert.equal(isSmokeTest({ DESKTOP_DJANGO_SMOKE_TEST: "0" }), false);
  assert.equal(isSmokeTest({}), false);
});

test("every smoke run gets a fresh, empty scratch profile outside the real profile", () => {
  const root = makeTempRoot();
  const realUserDataDir = path.join(root, "real-profile");
  fs.mkdirSync(realUserDataDir);

  const first = resolveSmokeProfileDir({ realUserDataDir, tmpdir: root });
  const second = resolveSmokeProfileDir({ realUserDataDir, tmpdir: root });

  assert.notEqual(first, second);
  assert.ok(path.basename(first).startsWith(SMOKE_PROFILE_PREFIX));
  assert.equal(first, fs.realpathSync.native(first));
  assert.deepEqual(fs.readdirSync(first), []);
  assert.deepEqual(fs.readdirSync(realUserDataDir), []);
});

test("smoke profile ignores any requested profile directory", () => {
  const root = makeTempRoot();
  const realUserDataDir = path.join(root, "real-profile");
  const previous = process.env.DESKTOP_DJANGO_SMOKE_PROFILE_DIR;
  process.env.DESKTOP_DJANGO_SMOKE_PROFILE_DIR = realUserDataDir;
  try {
    const profile = resolveSmokeProfileDir({ realUserDataDir, tmpdir: root });
    assert.notEqual(profile, realUserDataDir);
    assert.equal(fs.existsSync(realUserDataDir), false);
  } finally {
    if (previous === undefined) {
      delete process.env.DESKTOP_DJANGO_SMOKE_PROFILE_DIR;
    } else {
      process.env.DESKTOP_DJANGO_SMOKE_PROFILE_DIR = previous;
    }
  }
});

test("smoke profile refuses a temp parent inside the real profile", (t) => {
  const root = makeTempRoot();
  const realUserDataDir = path.join(root, "real-profile");
  const nestedTmp = path.join(realUserDataDir, "tmp");
  fs.mkdirSync(nestedTmp, { recursive: true });
  const linkedTmp = path.join(root, "linked-tmp");
  const candidates = [realUserDataDir, nestedTmp];
  if (linkDir(nestedTmp, linkedTmp, t)) {
    candidates.push(linkedTmp);
  }

  for (const tmpdir of candidates) {
    assert.throws(
      () => resolveSmokeProfileDir({ realUserDataDir, tmpdir }),
      /must not be inside the real application data directory/
    );
  }
  assert.deepEqual(fs.readdirSync(nestedTmp), []);
});

test("smoke profile accepts a sibling whose name starts with dots", () => {
  const root = makeTempRoot();
  const realUserDataDir = path.join(root, "real-profile");
  const dottedTmp = path.join(root, "..tmp");
  fs.mkdirSync(dottedTmp);

  const profile = resolveSmokeProfileDir({ realUserDataDir, tmpdir: dottedTmp });
  assert.equal(path.dirname(profile), fs.realpathSync.native(dottedTmp));
});

test(
  "smoke profile compares case-insensitively on macOS and Windows",
  { skip: !["darwin", "win32"].includes(process.platform) },
  () => {
    const root = makeTempRoot();
    const realUserDataDir = path.join(root, "Real-Profile");
    const tmpdir = path.join(root, "REAL-PROFILE", "tmp");
    fs.mkdirSync(tmpdir, { recursive: true });

    assert.throws(
      () => resolveSmokeProfileDir({ realUserDataDir, tmpdir }),
      /must not be inside the real application data directory/
    );
  }
);

test("smoke profile requires the real user-data directory", () => {
  assert.throws(() => resolveSmokeProfileDir({}), /real user-data directory/);
});
