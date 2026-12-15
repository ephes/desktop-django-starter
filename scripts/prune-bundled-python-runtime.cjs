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

// pip and ensurepip ship vendored CA bundles (pip/_vendor/certifi) and are
// never used by the packaged app: staging installs packages with the external
// uv tool. Removing them keeps stale trust stores and package installers out of
// the signed bundle.
const INSTALLER_SCRIPT_PATTERN = /^pip(\d+(\.\d+)?)?(\.exe)?$/i;
const INSTALLER_SITE_PACKAGE_PATTERN = /^pip($|-.*\.(dist-info|egg-info)$)/i;

function getStdlibRoots(pythonRoot) {
  const roots = [];
  const posixLibRoot = path.join(pythonRoot, "lib");
  if (fs.existsSync(posixLibRoot)) {
    for (const entry of fs.readdirSync(posixLibRoot, { withFileTypes: true })) {
      if (entry.isDirectory() && /^python\d+\.\d+t?$/.test(entry.name)) {
        roots.push(path.join(posixLibRoot, entry.name));
      }
    }
  }

  // Windows standalone runtimes keep the stdlib directly under Lib/.
  const windowsLibRoot = path.join(pythonRoot, "Lib");
  if (
    fs.existsSync(path.join(windowsLibRoot, "os.py"))
    && !roots.some((root) => root === windowsLibRoot)
  ) {
    roots.push(windowsLibRoot);
  }

  return roots;
}

function findBundledPythonInstallers(pythonRoot) {
  const found = [];

  for (const scriptsDir of ["bin", "Scripts"]) {
    const scriptsRoot = path.join(pythonRoot, scriptsDir);
    if (!fs.existsSync(scriptsRoot)) {
      continue;
    }
    for (const entry of fs.readdirSync(scriptsRoot)) {
      if (INSTALLER_SCRIPT_PATTERN.test(entry)) {
        found.push(path.join(scriptsRoot, entry));
      }
    }
  }

  for (const stdlibRoot of getStdlibRoots(pythonRoot)) {
    const ensurepipRoot = path.join(stdlibRoot, "ensurepip");
    if (fs.existsSync(ensurepipRoot)) {
      found.push(ensurepipRoot);
    }

    const sitePackagesRoot = path.join(stdlibRoot, "site-packages");
    if (!fs.existsSync(sitePackagesRoot)) {
      continue;
    }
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
    .map((targetPath) => toPortableRelativePath(pythonRoot, targetPath))
    .sort();
  if (remaining.length > 0) {
    throw new Error(
      `Bundled Python runtime still contains package installers: ${remaining.join(", ")}`
    );
  }
}

function pruneBundledPythonRuntime(pythonRoot) {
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

  for (const targetPath of findBundledPythonInstallers(pythonRoot)) {
    if (removeIfPresent(targetPath)) {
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
