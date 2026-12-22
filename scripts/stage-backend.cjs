#!/usr/bin/env node

const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

const {
  DEFAULT_BUNDLED_PYTHON_VERSION,
  resolveBundledPythonExecutable,
  writeRuntimeManifest
} = require("./bundled-python.cjs");
const { materializeSymlinks, preflightRuntime } = require("./materialize-symlinks.cjs");
const {
  assertNoBundledPythonInstallers,
  pruneBundledPythonRuntime
} = require("./prune-bundled-python-runtime.cjs");

const repoRoot = path.resolve(__dirname, "..");
const stageRoot = path.join(repoRoot, ".stage");
const publishedBackendRoot = path.join(stageRoot, "backend");
const previousBackendRoot = path.join(stageRoot, ".backend-previous");
const publisherPrefix = ".backend-publisher-";
fs.mkdirSync(stageRoot, { recursive: true });
const workRoot = fs.mkdtempSync(path.join(stageRoot, ".backend-build-"));
const backendRoot = path.join(workRoot, "backend");
const sourceRoot = path.join(workRoot, "source");
const buildRoot = path.join(workRoot, ".build");
const pythonInstallRoot = path.join(workRoot, ".python-downloads");
const runtimeDataRoot = path.join(workRoot, "runtime-data");
const uvCommand = process.platform === "win32" ? "uv.exe" : "uv";
const bundledPythonRequest = process.env.DESKTOP_DJANGO_BUNDLED_PYTHON_VERSION
  || DEFAULT_BUNDLED_PYTHON_VERSION;
const PACKAGED_STAGE_SECRET_KEY = "desktop-django-starter-packaged-stage-secret";
const PROCESS_GUARD_FILENAME = "desktop_process_guard.py";

function copyRequiredFiles() {
  fs.mkdirSync(backendRoot, { recursive: true });
  fs.mkdirSync(buildRoot, { recursive: true });
  fs.mkdirSync(pythonInstallRoot, { recursive: true });
  fs.mkdirSync(runtimeDataRoot, { recursive: true });

  // Copy project files from sourceRoot only, never from repoRoot: it holds no
  // file that git ignores.
  exportSources();
  fs.cpSync(path.join(sourceRoot, "manage.py"), path.join(backendRoot, "manage.py"));
  fs.cpSync(path.join(sourceRoot, "src"), path.join(backendRoot, "src"), { recursive: true, dereference: true });
  copyProcessGuard();
}

// Everything staged or built into the wheel comes from this copy of the files
// git tracks, plus new files it does not ignore. A developer's .env, database
// and uploads must not reach an installer.
function exportSources() {
  const omitted = [];
  if (exportGitFiles(repoRoot, sourceRoot, "", omitted) === 0) {
    throw new Error(
      `Staging needs git to tell project files from private ones, but git lists no files in ${repoRoot}.`
    );
  }
  omitOutsideLinks(sourceRoot, omitted);

  // Build backends that derive the version from git look for it next to the project.
  if (fs.existsSync(path.join(repoRoot, ".git"))) {
    const gitDir = runGit(repoRoot, ["rev-parse", "--absolute-git-dir"]).trimEnd();
    fs.writeFileSync(path.join(sourceRoot, ".git"), `gitdir: ${gitDir}\n`);
  }

  if (omitted.length > 0) {
    process.stderr.write(
      "Left out of the package because git ignores them or they are not committed:\n"
      + omitted.sort().map((name) => `- ${name}\n`).join("")
    );
  }
}

function runGit(cwd, args, stdio = "pipe") {
  // Repository variables of a calling git hook must not redirect the listing.
  const env = { ...process.env };
  for (const name of ["GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX"]) {
    delete env[name];
  }
  try {
    return capture("git", args, { cwd, env, stdio, maxBuffer: 256 * 1024 * 1024 });
  } catch (error) {
    throw new Error(`Staging needs git to tell project files from private ones: ${error.message}`);
  }
}

function listGitFiles(root, args) {
  return runGit(root, ["ls-files", "-z", ...args]).split("\0").filter(Boolean);
}

const GENERATED_PATH = /(^|\/)(\.stage|node_modules|\.?venv|__pycache__|\.(mypy|pytest|ruff)_cache|\.DS_Store)(\/|$)/;
// Private even where the ignore rules forget them: only the committed version
// ships, never one that is merely added or was changed by local use.
const PRIVATE_PATH = /(^|\/)(\.env[^/]*|media\/.*|[^/]*\.(sqlite3?|db)([-.][^/]*)?)$/i;

function listCommittedFiles(root) {
  try {
    runGit(root, ["rev-parse", "--quiet", "--verify", "HEAD"]);
  } catch {
    return new Set(); // No commit yet.
  }
  return new Set(runGit(root, ["ls-tree", "-r", "-z", "--name-only", "HEAD"]).split("\0"));
}

function writeCommittedFile(root, name, target) {
  // Resolve Git LFS pointers, but never run a filter that decrypts the file.
  const usesLfs = runGit(root, ["check-attr", "-z", "filter", "--", name]).split("\0")[2] === "lfs";
  const output = fs.openSync(target, "w");
  try {
    runGit(root, ["cat-file", usesLfs ? "--filters" : "blob", `HEAD:./${name}`], ["ignore", output, "pipe"]);
  } finally {
    fs.closeSync(output);
  }
}

function exportGitFiles(from, to, prefix, omitted) {
  // Match whole project paths, also inside a submodule.
  const isProjectFile = (name) => !GENERATED_PATH.test(prefix + name);
  const isPrivate = (name) => PRIVATE_PATH.test(prefix + name);
  const ignored = listGitFiles(from, ["--others", "--ignored", "--exclude-standard", "--directory"]);
  omitted.push(...ignored.filter(isProjectFile).map((name) => prefix + name));

  const files = new Set(listGitFiles(from, ["--cached"]));
  for (const name of listGitFiles(from, ["--others", "--exclude-standard"]).filter(isProjectFile)) {
    // A trailing slash marks an unrelated repository inside this one.
    if (isPrivate(name) || name.endsWith("/")) {
      omitted.push(prefix + name);
    } else {
      files.add(name);
    }
  }

  const committed = listCommittedFiles(from);
  let copied = 0;
  for (const name of files) {
    const source = path.join(from, name);
    const target = path.join(to, name);
    const stats = fs.lstatSync(source, { throwIfNoEntry: false });
    if (!stats) {
      continue; // Deleted in the working tree.
    }
    if (stats.isDirectory()) {
      if (fs.existsSync(path.join(source, ".git"))) {
        copied += exportGitFiles(source, target, `${prefix}${name}/`, omitted);
      }
      continue;
    }
    // A private link, such as media -> ../uploads, may lead to files that have
    // other names and are not committed.
    const isPrivateLink = stats.isSymbolicLink() && (isPrivate(name) || isPrivate(`${name}/`));
    if (isPrivateLink || (isPrivate(name) && !committed.has(name))) {
      omitted.push(prefix + name);
      continue;
    }
    fs.mkdirSync(path.dirname(target), { recursive: true });
    if (isPrivate(name)) {
      writeCommittedFile(from, name, target);
    } else {
      fs.cpSync(source, target, { verbatimSymlinks: true });
    }
    copied += 1;
  }
  return copied;
}

// A link could still pull in a file that was left out.
function omitOutsideLinks(root, omitted) {
  const realRoot = fs.realpathSync(root);
  for (const entry of fs.readdirSync(root, { recursive: true, withFileTypes: true })) {
    if (!entry.isSymbolicLink()) {
      continue;
    }
    const link = path.join(entry.parentPath, entry.name);
    let target;
    try {
      target = fs.realpathSync(link);
    } catch {
      target = null;
    }
    if (!target?.startsWith(realRoot + path.sep)) {
      fs.unlinkSync(link);
      omitted.push(path.relative(root, link).split(path.sep).join("/"));
    }
  }
}

function copyProcessGuard() {
  // Part of this tool, not a project file.
  // The shells start every backend process through this launcher (job object
  // on Windows, exit when the shell's stdin pipe closes, orphan marker).
  fs.cpSync(
    path.join(__dirname, PROCESS_GUARD_FILENAME),
    path.join(backendRoot, PROCESS_GUARD_FILENAME)
  );
}

function run(command, args, options = {}) {
  const result = spawnSync(command, args, {
    stdio: "inherit",
    ...options
  });

  if (result.error) {
    throw result.error;
  }

  if (result.status !== 0) {
    const error = new Error(`${command} failed with exit status ${result.status ?? 1}.`);
    error.exitCode = result.status ?? 1;
    throw error;
  }
}

function capture(command, args, options = {}) {
  const result = spawnSync(command, args, {
    encoding: "utf8",
    ...options
  });

  if (result.error) {
    throw result.error;
  }

  if (result.status !== 0) {
    process.stderr.write(result.stderr || "");
    const error = new Error(`${command} failed with exit status ${result.status ?? 1}.`);
    error.exitCode = result.status ?? 1;
    throw error;
  }

  return result.stdout;
}

function findDownloadedRuntimeRoot() {
  const runtimeDirs = fs.readdirSync(pythonInstallRoot, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && !entry.name.startsWith("."))
    .map((entry) => path.join(pythonInstallRoot, entry.name));

  if (runtimeDirs.length !== 1) {
    throw new Error(
      `Expected exactly one downloaded Python runtime in ${pythonInstallRoot}, found ${runtimeDirs.length}.`
    );
  }

  return runtimeDirs[0];
}

function stageBundledPythonRuntime() {
  run(
    uvCommand,
    [
      "python",
      "install",
      "--no-config",
      "--no-bin",
      "--install-dir",
      pythonInstallRoot,
      bundledPythonRequest
    ],
    { cwd: repoRoot }
  );

  const downloadedRuntime = findDownloadedRuntimeRoot();
  preflightRuntime(downloadedRuntime);
  fs.cpSync(downloadedRuntime, path.join(backendRoot, "python"), {
    recursive: true,
    dereference: true
  });
  // uv's standalone runtimes can still leave link-shaped seams behind on some
  // platforms, so normalize the staged tree before packaging it as resources.
  materializeSymlinks(path.join(backendRoot, "python"));
  const removed = pruneBundledPythonRuntime(path.join(backendRoot, "python"));
  if (removed.length > 0) {
    process.stdout.write("Pruned bundled Python GUI and installer artifacts:\n");
    for (const entry of removed) {
      process.stdout.write(`- ${entry}\n`);
    }
  }
  return resolveBundledPythonExecutable(backendRoot);
}

function readRuntimeInfo(pythonExecutable) {
  const script = `
import json
import sys
import sysconfig

print(json.dumps({
    "version": sys.version.split()[0],
    "root": sysconfig.get_paths()["data"],
    "executable": sys.executable,
    "purelib": sysconfig.get_paths()["purelib"],
    "scripts": sysconfig.get_paths()["scripts"],
}))
`.trim();

  const output = capture(
    pythonExecutable,
    ["-c", script]
  );

  return JSON.parse(output);
}

function buildWheel() {
  run(uvCommand, ["build", "--wheel", "--out-dir", buildRoot], { cwd: sourceRoot });

  const wheelName = fs.readdirSync(buildRoot).find((entry) => entry.endsWith(".whl"));
  if (!wheelName) {
    throw new Error(`No wheel was produced in ${buildRoot}.`);
  }

  return path.join(buildRoot, wheelName);
}

function exportLockedRequirements() {
  const lockPath = path.join(repoRoot, "uv.lock");
  if (!fs.existsSync(lockPath)) {
    return null;
  }

  const requirementsPath = path.join(buildRoot, "requirements.txt");
  run(
    uvCommand,
    [
      "export",
      "--frozen",
      "--no-dev",
      "--no-emit-project",
      "--format",
      "requirements.txt",
      "--output-file",
      requirementsPath
    ],
    { cwd: repoRoot }
  );
  return requirementsPath;
}

function installBundledPackages(pythonExecutable, wheelPath) {
  const pipInstall = [
    "pip",
    "install",
    "--no-config",
    "--python",
    pythonExecutable,
    "--system",
    "--break-system-packages"
  ];
  const requirementsPath = exportLockedRequirements();

  if (requirementsPath) {
    // Install exactly the versions and hashes from uv.lock, then the app wheel
    // without letting it pull anything else from the index.
    run(uvCommand, [...pipInstall, "--require-hashes", "-r", requirementsPath], { cwd: repoRoot });
    run(uvCommand, [...pipInstall, "--reinstall", "--no-deps", wheelPath], { cwd: repoRoot });
    return;
  }

  process.stderr.write(
    "warning: no uv.lock next to the project; resolving bundled dependencies from the index.\n"
  );
  run(uvCommand, [...pipInstall, "--reinstall", wheelPath], { cwd: repoRoot });
}

function runPackagedManageCommand(pythonExecutable, args) {
  run(pythonExecutable, ["manage.py", ...args], {
    cwd: backendRoot,
    env: {
      ...process.env,
      DJANGO_SETTINGS_MODULE: "desktop_django_starter.settings.packaged",
      // This stage-only fallback covers build-time manage.py commands so the
      // build never writes a per-install secret_key file into stage data.
      // Installed apps generate their own key in the app-data directory.
      DJANGO_SECRET_KEY: process.env.DJANGO_SECRET_KEY || PACKAGED_STAGE_SECRET_KEY,
      DESKTOP_DJANGO_APP_DATA_DIR: runtimeDataRoot,
      DESKTOP_DJANGO_BUNDLE_DIR: backendRoot,
      PYTHONUNBUFFERED: "1"
    }
  });
}

// Packaged Python must not write bytecode into the signed app bundle, so ship
// all of it: without valid bytecode every process recompiles its imports.
// Unchecked hashes stay valid when packaging or installing changes file times.
function compileBytecode(pythonExecutable) {
  const result = spawnSync(
    pythonExecutable,
    [
      // Isolated: PYTHONPYCACHEPREFIX or PYTHONOPTIMIZE would misplace the files.
      "-I", "-m", "compileall", "-q", "-f",
      "--invalidation-mode", "unchecked-hash",
      // Keep the build machine's paths out of the shipped files.
      "-s", backendRoot,
      backendRoot
    ],
    { stdio: "inherit" }
  );
  if (result.error) {
    throw result.error;
  }
  if (result.status !== 0) {
    // Packages may ship templates or test data that are not valid Python.
    process.stderr.write("warning: some bundled Python files could not be compiled to bytecode.\n");
  }
}

function withBackendPublisher(action) {
  // Claim a unique name before listing contenders. Two live contenders cannot
  // both miss each other's claim. A dead owner's name can be removed without
  // unlinking a later contender's claim.
  const claim = fs.mkdtempSync(path.join(stageRoot, `${publisherPrefix}${process.pid}-`));
  try {
    for (const entry of fs.readdirSync(stageRoot, { withFileTypes: true })) {
      const owner = /^\.backend-publisher-([1-9]\d*)-[a-zA-Z0-9]{6}$/.exec(entry.name);
      const contender = path.join(stageRoot, entry.name);
      if (!owner || !entry.isDirectory() || contender === claim) {
        continue;
      }
      try {
        process.kill(Number(owner[1]), 0);
      } catch (error) {
        if (error.code === "ESRCH") {
          try {
            fs.rmdirSync(contender);
          } catch (cleanupError) {
            if (cleanupError.code !== "ENOENT") throw cleanupError;
          }
          continue;
        }
        if (error.code !== "EPERM") throw error;
      }
      throw new Error(
        `Backend publication is busy (PID ${owner[1]}); retry staging. If PID ${owner[1]} `
        + `is not a staging process, remove the stale claim ${contender}.`
      );
    }
    action();
  } finally {
    try {
      fs.rmdirSync(claim);
    } catch (error) {
      process.stderr.write(`Could not remove backend publisher claim ${claim}: ${error.message}\n`);
    }
  }
}

function recoverBackend(retiredName) {
  const previous = fs.lstatSync(previousBackendRoot, { throwIfNoEntry: false });
  if (!previous) return;
  if (!previous.isDirectory()) {
    throw new Error(`Expected a saved backend directory at ${previousBackendRoot}.`);
  }
  if (fs.lstatSync(publishedBackendRoot, { throwIfNoEntry: false })) {
    fs.renameSync(previousBackendRoot, path.join(workRoot, retiredName));
  } else {
    fs.renameSync(previousBackendRoot, publishedBackendRoot);
  }
}

// The fixed backup path records the previous tree as soon as it is moved.
function publishBackend() {
  recoverBackend("superseded-backend");
  const hadPrevious = Boolean(fs.lstatSync(publishedBackendRoot, { throwIfNoEntry: false }));
  if (hadPrevious) {
    fs.renameSync(publishedBackendRoot, previousBackendRoot);
  }
  try {
    fs.renameSync(backendRoot, publishedBackendRoot);
  } catch (error) {
    if (hadPrevious) {
      try {
        fs.renameSync(previousBackendRoot, publishedBackendRoot);
      } catch (restoreError) {
        throw new Error(
          `Backend publication failed: ${error.message} Rollback failed: ${restoreError.message} `
          + `Previous backend kept at ${previousBackendRoot}; retry staging to recover it.`
        );
      }
    }
    throw error;
  }
  if (hadPrevious) {
    try {
      recoverBackend("previous-backend");
    } catch (error) {
      throw new Error(
        `Backend promoted at ${publishedBackendRoot}, but could not retire ${previousBackendRoot}: ${error.message}`
      );
    }
  }
}

function validateBackend() {
  for (const name of ["manage.py", PROCESS_GUARD_FILENAME, "runtime-manifest.json"]) {
    if (!fs.statSync(path.join(backendRoot, name)).isFile()) {
      throw new Error(`Staged backend is missing required file ${name}.`);
    }
  }
  for (const name of ["staticfiles"]) {
    if (!fs.statSync(path.join(backendRoot, name)).isDirectory()) {
      throw new Error(`Staged backend is missing required directory ${name}.`);
    }
  }
  if (!fs.statSync(resolveBundledPythonExecutable(backendRoot)).isFile()) {
    throw new Error("Staged Python executable is not a file.");
  }
  // Package installs must not bring pip (and its vendored CA bundle) back.
  assertNoBundledPythonInstallers(path.join(backendRoot, "python"));
}

try {
  withBackendPublisher(() => recoverBackend("recovered-backend"));
  copyRequiredFiles();
  const bundledPython = stageBundledPythonRuntime();
  writeRuntimeManifest(backendRoot, readRuntimeInfo(bundledPython));
  installBundledPackages(bundledPython, buildWheel());
  runPackagedManageCommand(bundledPython, ["collectstatic", "--noinput"]);
  compileBytecode(bundledPython);
  validateBackend();
  withBackendPublisher(publishBackend);
} catch (error) {
  process.stderr.write(`${error.message}\n`);
  process.exitCode = error.exitCode ?? 1;
} finally {
  try {
    fs.rmSync(workRoot, { recursive: true, force: true });
  } catch (error) {
    const live = process.exitCode ? "" : `Backend promoted at ${publishedBackendRoot}. `;
    process.stderr.write(`${live}Could not remove backend staging directory ${workRoot}: ${error.message}\n`);
    process.exitCode ??= 1;
  }
}
if (!process.exitCode) {
  process.stdout.write(`Staged backend bundle at ${publishedBackendRoot}\n`);
}
