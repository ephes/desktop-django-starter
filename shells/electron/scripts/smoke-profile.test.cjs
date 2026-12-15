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

test("isSmokeTest only accepts the explicit smoke flag", () => {
  assert.equal(isSmokeTest({ DESKTOP_DJANGO_SMOKE_TEST: "1" }), true);
  assert.equal(isSmokeTest({ DESKTOP_DJANGO_SMOKE_TEST: "0" }), false);
  assert.equal(isSmokeTest({}), false);
});

test("smoke profile defaults to a fresh scratch directory outside the real profile", () => {
  const root = makeTempRoot();
  const realUserDataDir = path.join(root, "real-profile");
  fs.mkdirSync(realUserDataDir);

  const first = resolveSmokeProfileDir({ env: {}, realUserDataDir, tmpdir: root });
  const second = resolveSmokeProfileDir({ env: {}, realUserDataDir, tmpdir: root });

  assert.notEqual(first, second);
  assert.ok(path.basename(first).startsWith(SMOKE_PROFILE_PREFIX));
  assert.deepEqual(fs.readdirSync(first), []);
  assert.deepEqual(fs.readdirSync(realUserDataDir), []);
});

test("smoke profile accepts an explicit absolute scratch directory for persistence checks", () => {
  const root = makeTempRoot();
  const requested = path.join(root, "scratch", "profile");

  const resolved = resolveSmokeProfileDir({
    env: { DESKTOP_DJANGO_SMOKE_PROFILE_DIR: requested },
    realUserDataDir: path.join(root, "real-profile")
  });

  assert.equal(resolved, fs.realpathSync.native(requested));
  assert.ok(fs.statSync(requested).isDirectory());
});

test("smoke profile rejects relative paths and overlap with the real profile", () => {
  const root = makeTempRoot();
  const realUserDataDir = path.join(root, "real-profile");

  for (const requested of [
    "relative/profile",
    realUserDataDir,
    path.join(realUserDataDir, "nested"),
    root
  ]) {
    assert.throws(
      () => resolveSmokeProfileDir({
        env: { DESKTOP_DJANGO_SMOKE_PROFILE_DIR: requested },
        realUserDataDir
      }),
      /DESKTOP_DJANGO_SMOKE_PROFILE_DIR/
    );
  }
  assert.equal(fs.existsSync(realUserDataDir), false);
});

test("smoke profile requires the real user-data directory", () => {
  assert.throws(() => resolveSmokeProfileDir({ env: {} }), /real user-data directory/);
});

test("smoke profile rejects links that alias the real profile", (t) => {
  const root = makeTempRoot();
  const realUserDataDir = path.join(root, "real-profile");
  fs.mkdirSync(realUserDataDir);
  const alias = path.join(root, "alias");
  try {
    fs.symlinkSync(realUserDataDir, alias, process.platform === "win32" ? "junction" : "dir");
  } catch (error) {
    t.skip(`cannot create directory links here: ${error.message}`);
    return;
  }

  for (const requested of [alias, path.join(alias, "nested")]) {
    assert.throws(
      () => resolveSmokeProfileDir({
        env: { DESKTOP_DJANGO_SMOKE_PROFILE_DIR: requested },
        realUserDataDir
      }),
      /must not overlap/
    );
  }
  assert.deepEqual(fs.readdirSync(realUserDataDir), []);
});

test("smoke profile rejects a real profile reached through a linked parent", (t) => {
  const root = makeTempRoot();
  const realParent = path.join(root, "real-parent");
  fs.mkdirSync(realParent);
  const linkedParent = path.join(root, "linked-parent");
  try {
    fs.symlinkSync(realParent, linkedParent, process.platform === "win32" ? "junction" : "dir");
  } catch (error) {
    t.skip(`cannot create directory links here: ${error.message}`);
    return;
  }

  assert.throws(
    () => resolveSmokeProfileDir({
      env: { DESKTOP_DJANGO_SMOKE_PROFILE_DIR: path.join(realParent, "profile", "smoke") },
      realUserDataDir: path.join(linkedParent, "profile")
    }),
    /must not overlap/
  );
});
