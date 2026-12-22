const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

// Copy the files git tracks, plus new files it does not ignore. A developer's
// .env, database and uploads must not reach an installer.
function exportProjectFiles(projectRoot, destination) {
  const omitted = [];
  if (exportGitFiles(projectRoot, destination, "", omitted) === 0) {
    throw new Error(
      `Staging needs git to tell project files from private ones, but git lists no files in ${projectRoot}.`
    );
  }
  omitOutsideLinks(destination, omitted);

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
  const result = spawnSync("git", args, {
    cwd, env, stdio, encoding: "utf8", maxBuffer: 256 * 1024 * 1024
  });
  if (result.error || result.status !== 0) {
    process.stderr.write(result.stderr || "");
    const reason = result.error?.message ?? `git failed with exit status ${result.status ?? 1}.`;
    throw new Error(`Staging needs git to tell project files from private ones: ${reason}`);
  }
  return result.stdout;
}

function listGitFiles(root, args) {
  return runGit(root, ["ls-files", "-z", ...args]).split("\0").filter(Boolean);
}

const GENERATED_PATH = /(^|\/)(\.stage|node_modules|\.?venv|__pycache__|\.(mypy|pytest|ruff)_cache|\.DS_Store)(\/|$)/;
// Private even where the ignore rules forget them: only the committed version
// ships, never one that is merely added or was changed by local use.
const PRIVATE_PATH = /(^|\/)(\.env[^/]*|media\/.*|local_settings\.py|secret_key|[^/]*\.(sqlite3?|db)([-.][^/]*)?)$/i;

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

module.exports = { exportProjectFiles, runGit };
