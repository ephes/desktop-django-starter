const fs = require("node:fs");
const path = require("node:path");

function toPortableRelativePath(rootPath, targetPath) {
  return path.relative(rootPath, targetPath).split(path.sep).join("/");
}

function removeIfPresent(targetPath) {
  if (!fs.existsSync(targetPath)) {
    return false;
  }

  fs.rmSync(targetPath, { recursive: true, force: true });
  return true;
}

// pip and ensurepip carry vendored CA bundles (pip/_vendor/certifi) and are
// never used by the packaged app: staging installs packages with the external
// uv tool. Removing them keeps stale trust stores and package installers out of
// the shipped runtime, so its TLS clients use the operating system trust store.
const INSTALLER_SCRIPT_PATTERN = /^pip(\d+(\.\d+)?)?(\.exe)?$/i;
const INSTALLER_SITE_PACKAGE_PATTERN = /^pip($|-.*\.(dist-info|egg-info)$)/i;

function entryExists(targetPath) {
  try {
    fs.lstatSync(targetPath);
    return true;
  } catch (error) {
    if (error.code === "ENOENT") return false;
    throw error;
  }
}

// Directories searched for installers must be real directories, so a link can
// neither hide an installer from the check nor send a removal outside the tree.
function isSearchableDirectory(directory) {
  if (!entryExists(directory)) return false;
  const stats = fs.lstatSync(directory);
  if (!stats.isDirectory() || stats.isSymbolicLink()) {
    throw new Error(`Unsafe runtime directory: ${directory}`);
  }
  return true;
}

// POSIX runtimes keep the stdlib under lib/pythonX.Y, Windows runtimes directly
// under Lib/ (on case-insensitive file systems both names reach one directory).
function getStdlibRoots(pythonRoot) {
  const roots = [];
  const posixLibRoot = path.join(pythonRoot, "lib");
  if (isSearchableDirectory(posixLibRoot)) {
    for (const name of fs.readdirSync(posixLibRoot)) {
      const candidate = path.join(posixLibRoot, name);
      if (/^python\d+\.\d+t?$/.test(name) && isSearchableDirectory(candidate)) {
        roots.push(candidate);
      }
    }
  }
  const windowsLibRoot = path.join(pythonRoot, "Lib");
  if (isSearchableDirectory(windowsLibRoot)) {
    roots.push(windowsLibRoot);
  }
  return roots;
}

function findBundledPythonInstallers(pythonRoot) {
  pythonRoot = path.resolve(pythonRoot);
  const found = [];
  for (const scriptsDir of ["bin", "Scripts"]) {
    const scriptsRoot = path.join(pythonRoot, scriptsDir);
    if (!isSearchableDirectory(scriptsRoot)) continue;
    for (const entry of fs.readdirSync(scriptsRoot)) {
      if (INSTALLER_SCRIPT_PATTERN.test(entry)) {
        found.push(path.join(scriptsRoot, entry));
      }
    }
  }
  for (const stdlibRoot of getStdlibRoots(pythonRoot)) {
    const ensurepipRoot = path.join(stdlibRoot, "ensurepip");
    if (entryExists(ensurepipRoot)) {
      found.push(ensurepipRoot);
    }
    const sitePackagesRoot = path.join(stdlibRoot, "site-packages");
    if (!isSearchableDirectory(sitePackagesRoot)) continue;
    for (const entry of fs.readdirSync(sitePackagesRoot)) {
      if (INSTALLER_SITE_PACKAGE_PATTERN.test(entry)) {
        found.push(path.join(sitePackagesRoot, entry));
      }
    }
  }
  return found;
}

function assertNoBundledPythonInstallers(pythonRoot) {
  const remaining = findBundledPythonInstallers(pythonRoot)
    .map((targetPath) => toPortableRelativePath(path.resolve(pythonRoot), targetPath))
    .sort();
  if (remaining.length > 0) {
    throw new Error(
      `Bundled Python runtime still contains package installers: ${remaining.join(", ")}`
    );
  }
}

function pruneBundledPythonRuntime(pythonRoot) {
  // Admit every directory that traversal will use before the first deletion.
  // Build staging is exclusive; this preflight does not support concurrent tree mutation.
  const admitDirectory = (directory, required = false) => {
    let stats;
    try { stats = fs.lstatSync(directory); }
    catch (error) { if (!required && error.code === "ENOENT") return false; throw error; }
    if (!stats.isDirectory() || stats.isSymbolicLink()
        || fs.realpathSync(directory) !== path.join(fs.realpathSync(path.dirname(directory)), path.basename(directory))) {
      throw new Error(`Unsafe runtime directory: ${directory}`);
    }
    return true;
  };
  pythonRoot = path.resolve(pythonRoot);
  admitDirectory(pythonRoot, true);
  admitDirectory(path.join(pythonRoot, "bin"));
  const library = path.join(pythonRoot, "lib");
  if (admitDirectory(library)) {
    for (const name of fs.readdirSync(library)) {
      if (!/^python\d+\.\d+$/.test(name)) continue;
      const stdlib = path.join(library, name);
      admitDirectory(stdlib, true);
      admitDirectory(path.join(stdlib, "lib-dynload"));
    }
  }
  const installers = findBundledPythonInstallers(pythonRoot);
  const removed = [];
  const binRoot = path.join(pythonRoot, "bin");
  const libRoot = path.join(pythonRoot, "lib");

  if (fs.existsSync(binRoot)) {
    for (const entry of fs.readdirSync(binRoot)) {
      if (/^idle3(\.\d+)?$/.test(entry)) {
        const targetPath = path.join(binRoot, entry);
        if (removeIfPresent(targetPath)) {
          removed.push(toPortableRelativePath(pythonRoot, targetPath));
        }
      }
    }
  }

  if (fs.existsSync(libRoot)) {
    for (const entry of fs.readdirSync(libRoot)) {
      if (/^(tcl|tk)\d/.test(entry) || /^(itcl|thread)\d/.test(entry)) {
        const targetPath = path.join(libRoot, entry);
        if (removeIfPresent(targetPath)) {
          removed.push(toPortableRelativePath(pythonRoot, targetPath));
        }
      } else if (/^lib(tcl|tk|itcl)/.test(entry)) {
        const targetPath = path.join(libRoot, entry);
        if (removeIfPresent(targetPath)) {
          removed.push(toPortableRelativePath(pythonRoot, targetPath));
        }
      }
    }

    for (const entry of fs.readdirSync(libRoot, { withFileTypes: true })) {
      if (!entry.isDirectory() || !/^python\d+\.\d+$/.test(entry.name)) {
        continue;
      }

      const stdlibRoot = path.join(libRoot, entry.name);

      for (const candidate of ["idlelib", "tkinter"]) {
        const targetPath = path.join(stdlibRoot, candidate);
        if (removeIfPresent(targetPath)) {
          removed.push(toPortableRelativePath(pythonRoot, targetPath));
        }
      }

      const dynloadRoot = path.join(stdlibRoot, "lib-dynload");
      if (!fs.existsSync(dynloadRoot)) {
        continue;
      }

      for (const dynloadEntry of fs.readdirSync(dynloadRoot)) {
        if (!/^_tkinter\./.test(dynloadEntry)) {
          continue;
        }

        const targetPath = path.join(dynloadRoot, dynloadEntry);
        if (removeIfPresent(targetPath)) {
          removed.push(toPortableRelativePath(pythonRoot, targetPath));
        }
      }
    }
  }

  for (const targetPath of installers) {
    // rmSync removes a link itself, never the tree it points to.
    if (entryExists(targetPath)) {
      fs.rmSync(targetPath, { recursive: true, force: true });
      removed.push(toPortableRelativePath(pythonRoot, targetPath));
    }
  }

  return removed.sort();
}

module.exports = {
  assertNoBundledPythonInstallers,
  findBundledPythonInstallers,
  pruneBundledPythonRuntime
};
