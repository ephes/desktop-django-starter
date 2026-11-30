const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");
const assert = require("node:assert/strict");

const { materializeSymlinks } = require("./materialize-symlinks.cjs");

function withTempRoot(testFn) {
  const tempRoot = fs.mkdtempSync(path.join(os.tmpdir(), "desktop-django-starter-symlink-"));
  try {
    return testFn(tempRoot);
  } finally {
    fs.rmSync(tempRoot, { recursive: true, force: true });
  }
}

test("materializeSymlinks replaces file symlinks with copied files", () => {
  withTempRoot((rootPath) => {
    const sourceDir = path.join(rootPath, "source");
    const bundleDir = path.join(rootPath, "bundle");
    const sourceFile = path.join(sourceDir, "python3");
    const linkPath = path.join(bundleDir, "python");

    fs.mkdirSync(sourceDir, { recursive: true });
    fs.mkdirSync(bundleDir, { recursive: true });
    fs.writeFileSync(sourceFile, "python-binary");
    fs.symlinkSync(sourceFile, linkPath);

    materializeSymlinks(bundleDir);

    assert.equal(fs.lstatSync(linkPath).isSymbolicLink(), false);
    assert.equal(fs.readFileSync(linkPath, "utf8"), "python-binary");
  });
});

test("materializeSymlinks replaces directory symlinks and nested links", () => {
  withTempRoot((rootPath) => {
    const sourceDir = path.join(rootPath, "bundle", "source");
    const sourcePackageDir = path.join(sourceDir, "package");
    const sourceFile = path.join(sourcePackageDir, "python3.12");
    const nestedLink = path.join(sourcePackageDir, "python3");
    const bundleDir = path.join(rootPath, "bundle");
    const linkPath = path.join(bundleDir, "python");

    fs.mkdirSync(sourcePackageDir, { recursive: true });
    fs.writeFileSync(sourceFile, "python-runtime");
    fs.symlinkSync(sourceFile, nestedLink);
    fs.symlinkSync(sourcePackageDir, linkPath);

    materializeSymlinks(bundleDir);

    assert.equal(fs.lstatSync(linkPath).isSymbolicLink(), false);
    assert.equal(fs.lstatSync(path.join(linkPath, "python3")).isSymbolicLink(), false);
    assert.equal(fs.readFileSync(path.join(linkPath, "python3"), "utf8"), "python-runtime");
  });
});

test("materializeSymlinks raises a clear error for broken symlinks", () => {
  withTempRoot((rootPath) => {
    const bundleDir = path.join(rootPath, "bundle");
    const linkPath = path.join(bundleDir, "python");

    fs.mkdirSync(bundleDir, { recursive: true });
    fs.symlinkSync(path.join(rootPath, "missing-python"), linkPath);

    assert.throws(
      () => materializeSymlinks(bundleDir),
      /Broken symlink in staged runtime/
    );
  });
});

test("materializeSymlinks leaves normal files untouched", () => {
  withTempRoot((rootPath) => {
    const bundleDir = path.join(rootPath, "bundle");
    const filePath = path.join(bundleDir, "runtime-manifest.json");

    fs.mkdirSync(bundleDir, { recursive: true });
    fs.writeFileSync(filePath, "{\"schemaVersion\":1}\n");

    materializeSymlinks(bundleDir);

    assert.equal(fs.readFileSync(filePath, "utf8"), "{\"schemaVersion\":1}\n");
  });
});

for (const operation of ['copyFileSync', 'cpSync', 'chmodSync']) {
  test(`materialization preserves original link when ${operation} fails`, () => {
    withTempRoot(root => {
      const target = operation === 'cpSync' ? path.join(root, 'bundle', 'target') : path.join(root, 'target');
      const bundle = path.join(root, 'bundle');
      const link = path.join(bundle, 'python');
      fs.mkdirSync(bundle);
      if (operation === 'cpSync') {
        fs.mkdirSync(target);
        fs.writeFileSync(path.join(target, 'marker'), 'target');
      } else {
        fs.writeFileSync(target, 'target');
      }
      fs.symlinkSync(target, link, operation === 'cpSync' ? 'junction' : 'file');
      const original = fs[operation];
      let injected = 0;
      fs[operation] = (source, destination) => {
        injected++;
        if (operation === 'cpSync') {
          fs.mkdirSync(destination, { recursive: true });
          fs.writeFileSync(path.join(destination, 'partial'), 'partial');
        } else if (operation === 'copyFileSync') {
          fs.writeFileSync(destination, 'partial');
        }
        throw new Error(`injected ${operation}`);
      };
      try {
        assert.throws(() => materializeSymlinks(bundle), /injected/);
      } finally {
        fs[operation] = original;
      }
      assert.equal(injected, 1);
      assert.ok(fs.lstatSync(link).isSymbolicLink());
      assert.equal(fs.realpathSync(link), fs.realpathSync(target));
      assert.deepEqual(fs.readdirSync(bundle).sort(), operation === 'cpSync' ? ['python', 'target'] : ['python']);
      assert.equal(fs.readFileSync(operation === 'cpSync' ? path.join(target, 'marker') : target, 'utf8'), 'target');
    });
  });
}

test('materialization keeps executable permissions', () => withTempRoot(root => {
  const target = path.join(root, 'target');
  const bundle = path.join(root, 'bundle');
  fs.mkdirSync(bundle);
  fs.writeFileSync(target, 'executable');
  fs.chmodSync(target, 0o755);
  const expected = fs.statSync(target).mode & 0o777;
  fs.symlinkSync(target, path.join(bundle, 'python'), 'file');
  materializeSymlinks(bundle);
  assert.equal(fs.statSync(path.join(bundle, 'python')).mode & 0o777, expected);
}));


for (const kind of ['file', 'directory']) {
  test(`materialization restores ${kind} link if publication fails`, () => withTempRoot(root => {
    const target = kind === 'directory' ? path.join(root, 'bundle', 'target') : path.join(root, 'target');
    const bundle = path.join(root, 'bundle');
    const link = path.join(bundle, 'python');
    fs.mkdirSync(bundle);
    if (kind === 'directory') fs.mkdirSync(target);
    else fs.writeFileSync(target, 'target');
    fs.symlinkSync(target, link, kind === 'directory' ? 'junction' : 'file');
    const originalRename = fs.renameSync;
    let injected = false;
    fs.renameSync = (source, destination) => {
      if (destination === link && !injected) {
        injected = true;
        throw new Error('injected publication failure');
      }
      return originalRename(source, destination);
    };
    try {
      assert.throws(() => materializeSymlinks(bundle), /injected publication failure/);
    } finally {
      fs.renameSync = originalRename;
    }
    assert.equal(injected, true);
    assert.ok(fs.lstatSync(link).isSymbolicLink());
    assert.equal(fs.realpathSync(link), fs.realpathSync(target));
    assert.deepEqual(fs.readdirSync(bundle).sort(), kind === 'directory' ? ['python', 'target'] : ['python']);
  }));
}

for (const kind of ['self', 'parent', 'external', 'entries', 'bytes']) {
  test(`materialization preflight rejects ${kind} before any copy`, () => withTempRoot(root => {
    const bundle = path.join(root, 'bundle');
    fs.mkdirSync(path.join(bundle, 'lib'), { recursive: true });
    fs.writeFileSync(path.join(bundle, 'lib/library'), 'library', { mode: 0o755 });
    const sentinel = path.join(bundle, 'a-library');
    fs.symlinkSync('lib/library', sentinel);
    if (kind === 'external') {
      fs.mkdirSync(path.join(root, 'external'));
      fs.symlinkSync(path.join(root, 'external'), path.join(bundle, 'z-bad'), 'junction');
    } else if (kind === 'self' || kind === 'parent') {
      fs.symlinkSync(kind === 'self' ? '.' : '..', path.join(bundle, 'lib/z-bad'), 'junction');
    }
    const copy = fs.copyFileSync;
    const cp = fs.cpSync;
    let copies = 0;
    fs.copyFileSync = () => { copies++; throw new Error('copy must not start'); };
    fs.cpSync = () => { copies++; throw new Error('copy must not start'); };
    try {
      assert.throws(() => materializeSymlinks(bundle, {
        maxEntries: kind === 'entries' ? 2 : 100,
        maxBytes: kind === 'bytes' ? 1 : 10000
      }), /cycle|outside runtime|budget/i);
    } finally { fs.copyFileSync = copy; fs.cpSync = cp; }
    assert.equal(copies, 0);
    assert.ok(fs.lstatSync(sentinel).isSymbolicLink());
    assert.equal(fs.readFileSync(sentinel, 'utf8'), 'library');
    assert.deepEqual(fs.readdirSync(bundle).sort(), kind === 'external' ? ['a-library', 'lib', 'z-bad'] : ['a-library', 'lib']);
  }));
}

for (const maxBytes of [1, 100]) {
  test(`materialization preflight reports close failure with a ${maxBytes}-byte budget`, t => withTempRoot(root => {
    const bundle = path.join(root, 'bundle');
    const lib = path.join(bundle, 'lib');
    const library = path.join(lib, 'library');
    const link = path.join(bundle, 'a-library');
    const empty = path.join(root, 'empty');
    fs.mkdirSync(lib, { recursive: true });
    fs.writeFileSync(library, 'library');
    fs.writeFileSync(empty, '');
    fs.symlinkSync(empty, link, 'file');

    const open = fs.opendirSync;
    const libPath = fs.realpathSync(lib);
    const closeError = new Error('injected directory close failure');
    const closed = [];
    t.mock.method(fs, 'opendirSync', directoryPath => {
      const directory = open(directoryPath);
      const close = directory.closeSync.bind(directory);
      directory.closeSync = () => {
        closed.push(directoryPath);
        close();
        if (directoryPath === libPath) throw closeError;
      };
      return directory;
    });

    assert.throws(() => materializeSymlinks(bundle, { maxBytes }), error => {
      if (maxBytes === 1) {
        assert.match(error.message, /^Runtime materialization byte budget exceeded\./);
        assert.match(error.message, /injected directory close failure/);
        assert.deepEqual(error.cleanupErrors, [{ path: libPath, error: closeError }]);
      } else {
        assert.equal(error, closeError);
      }
      return true;
    });
    assert.deepEqual(closed, [libPath, fs.realpathSync(bundle)]);
    assert.deepEqual(fs.readdirSync(bundle).sort(), ['a-library', 'lib']);
    assert.equal(fs.readlinkSync(link), empty);
    assert.equal(fs.readFileSync(library, 'utf8'), 'library');
  }));
}

test('materialization refuses a directory that disappears during the copy walk', t => withTempRoot(root => {
  const bundle = path.join(root, 'bundle');
  const lib = path.join(bundle, 'lib');
  const moved = path.join(root, 'moved-lib');
  fs.mkdirSync(lib, { recursive: true });
  fs.writeFileSync(path.join(lib, 'library'), 'library');

  const lstat = fs.lstatSync;
  t.mock.method(fs, 'lstatSync', (entryPath, ...args) => {
    const stats = lstat(entryPath, ...args);
    if (entryPath === lib) fs.renameSync(lib, moved);
    return stats;
  });

  assert.throws(() => materializeSymlinks(bundle), error => {
    assert.equal(error.message, `Staged runtime directory disappeared during materialization: ${lib}`);
    assert.equal(error.cause.code, 'ENOENT');
    return true;
  });
  assert.equal(fs.readFileSync(path.join(moved, 'library'), 'utf8'), 'library');
}));

test('materialization is a no-op for a root missing before preflight', () => withTempRoot(root => {
  materializeSymlinks(path.join(root, 'missing'));
  assert.deepEqual(fs.readdirSync(root), []);
}));

for (const failure of ['copy', 'publish', 'rollback', 'committed']) {
  test(`materialization ${failure} with failed cleanup preserves outcome and paths`, () => withTempRoot(root => {
    const target = path.join(root, 'target');
    const bundle = path.join(root, 'bundle');
    const link = path.join(bundle, 'python');
    fs.mkdirSync(bundle);
    fs.writeFileSync(target, 'target');
    fs.symlinkSync(target, link);
    const primary = new Error(`primary ${failure}`);
    const cleanup = new Error('cleanup failure');
    const rollback = new Error('rollback failure');
    const copy = fs.copyFileSync;
    const rename = fs.renameSync;
    const rm = fs.rmSync;
    fs.copyFileSync = (...args) => { if (failure === 'copy') throw primary; return copy(...args); };
    fs.renameSync = (source, destination) => {
      if (destination === link && failure !== 'copy' && failure !== 'committed') {
        if (source.endsWith('original')) { if (failure === 'rollback') throw rollback; }
        else throw primary;
      }
      return rename(source, destination);
    };
    fs.rmSync = () => { throw cleanup; };
    let error;
    try { materializeSymlinks(bundle); } catch (caught) { error = caught; }
    finally { fs.copyFileSync = copy; fs.renameSync = rename; fs.rmSync = rm; }
    assert.ok(error);
    assert.equal(error.committed, failure === 'committed');
    const temp = fs.readdirSync(bundle).find(name => name.startsWith('.materialize-'));
    assert.ok(temp);
    assert.equal(error.temporaryRoot, path.join(bundle, temp));
    if (failure !== 'committed') assert.equal(error, primary);
    if (failure === 'rollback') {
      assert.equal(error.rollbackError, rollback);
      assert.ok(fs.lstatSync(error.originalPath).isSymbolicLink());
      assert.equal(fs.existsSync(link), false);
    } else {
      assert.equal(error.cleanupErrors[0].error, cleanup);
      assert.equal(fs.lstatSync(link).isSymbolicLink(), failure !== 'committed');
    }
    assert.equal(fs.readFileSync(target, 'utf8'), 'target');
  }));
}
