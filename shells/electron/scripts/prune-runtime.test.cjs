const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { pruneBundledPythonRuntime } = require('../../../scripts/prune-bundled-python-runtime.cjs');

for (const parent of ['.', 'bin', 'lib', 'lib/python3.14', 'lib/python3.14/lib-dynload']) {
  test(`pruning preflights symlinked parent ${parent} before any removal`, () => {
    const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'dds-prune-'));
    const root = path.join(temp, 'python');
    const external = path.join(temp, 'external');
    try {
      for (const base of [root, external]) {
        fs.mkdirSync(path.join(base, 'bin'), { recursive: true });
        fs.mkdirSync(path.join(base, 'lib/python3.14/lib-dynload'), { recursive: true });
        for (const name of ['bin/idle3', 'lib/tcl8.6', 'lib/python3.14/idlelib', 'lib/python3.14/lib-dynload/_tkinter.so']) {
          fs.writeFileSync(path.join(base, name), 'canary');
        }
      }
      const target = path.join(root, parent);
      fs.rmSync(target, { recursive: true });
      fs.symlinkSync(path.join(external, parent), target, 'junction');
      assert.throws(() => pruneBundledPythonRuntime(root), /Unsafe runtime directory/);
      assert.equal(fs.readFileSync(path.join(external, 'bin/idle3'), 'utf8'), 'canary');
      assert.equal(fs.readFileSync(path.join(external, 'lib/tcl8.6'), 'utf8'), 'canary');
      if (parent !== '.' && parent !== 'bin') assert.equal(fs.readFileSync(path.join(root, 'bin/idle3'), 'utf8'), 'canary');
    } finally { fs.rmSync(temp, { recursive: true, force: true }); }
  });
}

test('ordinary runtime prunes only Tk and IDLE and retains internal interpreter links', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'dds-prune-'));
  try {
    fs.mkdirSync(path.join(root, 'lib/python3.14/lib-dynload'), { recursive: true });
    fs.mkdirSync(path.join(root, 'bin'));
    for (const name of ['bin/idle3', 'lib/tcl8.6', 'lib/python3.14/tkinter', 'lib/python3.14/lib-dynload/_tkinter.so', 'bin/python3.14']) fs.writeFileSync(path.join(root, name), 'x');
    fs.symlinkSync('python3.14', path.join(root, 'bin/python3'));
    assert.deepEqual(pruneBundledPythonRuntime(root), ['bin/idle3', 'lib/python3.14/lib-dynload/_tkinter.so', 'lib/python3.14/tkinter', 'lib/tcl8.6']);
    assert.equal(fs.readFileSync(path.join(root, 'bin/python3'), 'utf8'), 'x');
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
});

const { assertNoBundledPythonInstallers } = require('../../../scripts/prune-bundled-python-runtime.cjs');

function writeTree(root, names) {
  for (const name of names) {
    fs.mkdirSync(path.dirname(path.join(root, name)), { recursive: true });
    fs.writeFileSync(path.join(root, name), 'x');
  }
}

test('pruning removes pip, ensurepip and their vendored CA bundles from a POSIX runtime', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'dds-prune-'));
  try {
    const installers = ['bin/pip', 'bin/pip3', 'bin/pip3.14', 'lib/python3.14/ensurepip/_bundled/pip-26.2.1-py3-none-any.whl',
      'lib/python3.14/site-packages/pip/_vendor/certifi/cacert.pem', 'lib/python3.14/site-packages/pip-26.2.1.dist-info/METADATA'];
    const kept = ['bin/python3.14', 'bin/pipeline-tool', 'lib/python3.14/site-packages/django/__init__.py',
      'lib/python3.14/site-packages/pipdeptree/__init__.py', 'lib/python3.14/venv/__init__.py'];
    writeTree(root, [...installers, ...kept]);
    assert.throws(() => assertNoBundledPythonInstallers(root), /still contains package installers: bin\/pip, bin\/pip3/);
    assert.deepEqual(pruneBundledPythonRuntime(root), ['bin/pip', 'bin/pip3', 'bin/pip3.14', 'lib/python3.14/ensurepip',
      'lib/python3.14/site-packages/pip', 'lib/python3.14/site-packages/pip-26.2.1.dist-info']);
    assertNoBundledPythonInstallers(root);
    for (const name of kept) assert.ok(fs.existsSync(path.join(root, name)), name);
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
});

for (const kept of [['Lib/os.py'], []]) {
  test(`pruning removes pip and ensurepip from a Windows runtime layout (${kept.length ? 'with' : 'without'} os.py)`, () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'dds-prune-'));
    try {
      const installers = ['Scripts/pip.exe', 'Scripts/pip3.14.exe', 'Lib/ensurepip/__init__.py',
        'Lib/site-packages/pip/__init__.py', 'Lib/site-packages/pip-26.0.1.dist-info/RECORD'];
      writeTree(root, ['python.exe', ...kept, ...installers]);
      assert.throws(() => assertNoBundledPythonInstallers(root), /Lib\/ensurepip/);
      pruneBundledPythonRuntime(root);
      assertNoBundledPythonInstallers(root);
      for (const name of installers) assert.ok(!fs.existsSync(path.join(root, name)), name);
      for (const name of ['python.exe', ...kept]) assert.ok(fs.existsSync(path.join(root, name)), name);
    } finally { fs.rmSync(root, { recursive: true, force: true }); }
  });
}

test('installer search refuses a linked site-packages before any removal', () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'dds-prune-'));
  try {
    const root = path.join(temp, 'python');
    writeTree(root, ['bin/idle3', 'lib/python3.14/os.py']);
    writeTree(temp, ['external/pip/__init__.py']);
    fs.symlinkSync(path.join(temp, 'external'), path.join(root, 'lib/python3.14/site-packages'), 'junction');
    assert.throws(() => pruneBundledPythonRuntime(root), /Unsafe runtime directory/);
    assert.throws(() => assertNoBundledPythonInstallers(root), /Unsafe runtime directory/);
    assert.ok(fs.existsSync(path.join(root, 'bin/idle3')));
    assert.ok(fs.existsSync(path.join(temp, 'external/pip/__init__.py')));
  } finally { fs.rmSync(temp, { recursive: true, force: true }); }
});

test('backend staging fails when a package install leaves an installer behind', () => {
  const stager = fs.readFileSync(path.join(__dirname, '../../../scripts/stage-backend.cjs'), 'utf8');
  const validate = stager.slice(stager.indexOf('function validateBackend('));
  assert.match(validate.slice(0, validate.indexOf('\n}\n')), /assertNoBundledPythonInstallers\(path\.join\(backendRoot, "python"\)\)/);
  assert.ok(stager.indexOf('installBundledPackages(bundledPython') < stager.indexOf('validateBackend();'));
});
