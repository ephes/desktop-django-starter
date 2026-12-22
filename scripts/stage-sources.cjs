#!/usr/bin/env node

// Packagers without the staged backend (Briefcase, `uv build`) copy whole
// folders. They read this filtered copy instead of the checkout.

const fs = require("node:fs");
const path = require("node:path");

const { exportProjectFiles } = require("./project-files.cjs");

const repoRoot = path.resolve(__dirname, "..");
const sourceRoot = path.join(repoRoot, ".stage", "source");

try {
  fs.rmSync(sourceRoot, { recursive: true, force: true });
  exportProjectFiles(repoRoot, sourceRoot);
  process.stdout.write(`Staged project sources at ${sourceRoot}\n`);
} catch (error) {
  // Leave nothing that a packager could take for a complete copy.
  fs.rmSync(sourceRoot, { recursive: true, force: true });
  process.stderr.write(`${error.message}\n`);
  process.exitCode = 1;
}
