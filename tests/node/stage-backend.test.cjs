const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const test = require('node:test');
const assert = require('node:assert/strict');

const scriptRoot = path.resolve(__dirname, '../../scripts');

function fixture(fn) {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'dds-stage-')));
  try {
    fs.mkdirSync(path.join(root, 'scripts'));
    for (const name of fs.readdirSync(scriptRoot).filter(n => n.endsWith('.cjs'))) {
      fs.copyFileSync(path.join(scriptRoot, name), path.join(root, 'scripts', name));
    }
    fs.copyFileSync(path.join(scriptRoot, 'desktop_process_guard.py'), path.join(root, 'scripts/desktop_process_guard.py'));
    fs.mkdirSync(path.join(root, 'src'));
    fs.writeFileSync(path.join(root, 'src/new.txt'), 'new-source');
    fs.writeFileSync(path.join(root, 'manage.py'), 'new-manage');
    fs.mkdirSync(path.join(root, '.stage/backend'), { recursive: true });
    fs.writeFileSync(path.join(root, '.stage/backend/last-success'), 'old-backend');
    fs.mkdirSync(path.join(root, '.stage/runtime-data'));
    fs.writeFileSync(path.join(root, '.stage/runtime-data/sentinel'), 'runtime-data');
    fs.writeFileSync(path.join(root, '.stage/unrelated'), 'unrelated');
    fs.writeFileSync(path.join(root, 'runner.cjs'), `
const fs = require('node:fs');
const path = require('node:path');
const root = __dirname;
const fail = process.argv[2];
const realRename = fs.renameSync;
const realSpawn = require('node:child_process').spawnSync;
const realRemove = fs.rmSync;
fs.rmSync = (target, options) => {
  if (fail.endsWith('-cleanup') && path.dirname(target) === path.join(root, '.stage') &&
      path.basename(target).startsWith('.backend-build-')) {
    throw new Error('injected scratch removal failure');
  }
  return realRemove(target, options);
};
let failedRename = false;
fs.renameSync = (source, dest) => {
  if (fail === 'publish' && dest === path.join(root, '.stage/backend') && !failedRename) {
    failedRename = true;
    fs.appendFileSync(path.join(root, 'trace'), 'publish\\n');
    throw new Error('injected publication failure');
  }
  const live = path.join(root, '.stage/backend');
  realRename(source, dest);
  if ((fail === 'interrupt-cutover' && source === live) ||
      (fail === 'interrupt-published' && dest === live)) {
    fs.appendFileSync(path.join(root, 'trace'), 'interrupted after rename\\n');
    process.kill(process.pid, 'SIGKILL');
  }
  if (fail === 'concurrent-cutover' && source === live) {
    const other = realSpawn(process.execPath, [__filename, 'download'], { encoding: 'utf8', timeout: 5000 });
    require('node:assert/strict').match(other.stderr, /Backend publication is busy.*remove the stale claim .*\.backend-publisher-/);
    require('node:assert/strict').equal(fs.existsSync(live), false);
  }
};
require('node:child_process').spawnSync = (command, args, options = {}) => {
  const operation = args[0] === 'manage.py' ? args[1] : args.slice(0, 2).join(' ');
  fs.appendFileSync(path.join(root, 'trace'), operation + '\\n');
  if ((['download', 'download-cleanup'].includes(fail) && operation === 'python install') ||
      (fail === 'install' && operation === 'pip install') ||
      (fail === 'runtime-info' && args[0] === '-c') ||
      (fail === 'collectstatic' && operation === 'collectstatic')) {
    return { status: 7, stderr: 'injected failure' };
  }
  if (args.includes('compileall')) {
    return realSpawn(process.platform === 'win32' ? 'python' : 'python3', args, options);
  }
  if (operation === 'python install') {
    const installRoot = path.join(args[args.indexOf('--install-dir') + 1], 'runtime');
    fs.mkdirSync(path.join(installRoot, 'bin'), { recursive: true });
    fs.writeFileSync(path.join(installRoot, 'bin/python3'), 'synthetic-interpreter', { mode: 0o755 });
    fs.writeFileSync(path.join(installRoot, 'python.exe'), 'synthetic-interpreter');
    if (fail === 'runtime-cycle') fs.symlinkSync('.', path.join(installRoot, 'cycle'), 'junction');
  } else if (args[0] === '-c') {
    const pythonRoot = process.platform === 'win32' ? path.dirname(command) : path.dirname(path.dirname(command));
    return { status: 0, stdout: JSON.stringify({ version: '3.14.0', root: pythonRoot, executable: command, purelib: path.join(pythonRoot, "lib/site-packages"), scripts: path.join(pythonRoot, "bin") }) };
  } else if (args[0] === 'build') {
    fs.writeFileSync(path.join(args[args.indexOf('--out-dir') + 1], 'synthetic.whl'), 'wheel');
  } else if (operation === 'collectstatic') {
    fs.mkdirSync(path.join(options.env.DESKTOP_DJANGO_BUNDLE_DIR, 'staticfiles'));
    fs.writeFileSync(path.join(options.env.DESKTOP_DJANGO_BUNDLE_DIR, 'staticfiles/new.txt'), 'static');
    fs.writeFileSync(path.join(options.env.DESKTOP_DJANGO_APP_DATA_DIR, 'build-only'), 'synthetic');
  }
  return { status: 0, stdout: '' };
};
require('./scripts/stage-backend.cjs');
`);
    fn(root);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

function run(root, fail, env = process.env) {
  return spawnSync(process.execPath, [path.join(root, 'runner.cjs'), fail], { encoding: 'utf8', timeout: 10000, env });
}

function preserved(root) {
  assert.equal(fs.readFileSync(path.join(root, '.stage/backend/last-success'), 'utf8'), 'old-backend');
  assert.equal(fs.readFileSync(path.join(root, '.stage/runtime-data/sentinel'), 'utf8'), 'runtime-data');
  assert.equal(fs.readFileSync(path.join(root, '.stage/unrelated'), 'utf8'), 'unrelated');
  assert.deepEqual(fs.readdirSync(path.join(root, '.stage')).sort(), ['backend', 'runtime-data', 'unrelated']);
}

for (const failure of ['missing-input', 'download', 'runtime-cycle', 'runtime-info', 'install', 'collectstatic', 'publish']) {
  test(`staging preserves last success and runtime data on ${failure}`, () => fixture(root => {
    if (failure === 'missing-input') fs.unlinkSync(path.join(root, 'manage.py'));
    const result = run(root, failure);
    assert.notEqual(result.status, 0);
    if (failure !== 'missing-input') {
      const operation = { 'runtime-cycle': 'python install', download: 'python install', 'runtime-info': '-c ', install: 'pip install', collectstatic: 'collectstatic', publish: 'publish' }[failure];
      assert.match(fs.readFileSync(path.join(root, 'trace'), 'utf8'), new RegExp(operation));
    }
    if (failure === 'runtime-cycle') {
      assert.match(result.stderr, /symlink cycle/);
      assert.doesNotMatch(fs.readFileSync(path.join(root, 'trace'), 'utf8'), /-c /);
    }
    preserved(root);
  }));
}

test('staging publishes a complete backend and preserves runtime data', () => fixture(root => {
  const result = run(root, 'success');
  assert.equal(result.status, 0, result.stderr);
  assert.equal(fs.existsSync(path.join(root, '.stage/backend/last-success')), false);
  assert.equal(fs.readFileSync(path.join(root, '.stage/backend/manage.py'), 'utf8'), 'new-manage');
  assert.equal(fs.readFileSync(path.join(root, '.stage/backend/staticfiles/new.txt'), 'utf8'), 'static');
  assert.ok(fs.existsSync(path.join(root, '.stage/backend/runtime-manifest.json')));
  assert.equal(fs.readFileSync(path.join(root, '.stage/runtime-data/sentinel'), 'utf8'), 'runtime-data');
  assert.equal(fs.existsSync(path.join(root, '.stage/runtime-data/build-only')), false);
  assert.deepEqual(fs.readdirSync(path.join(root, '.stage')).sort(), ['backend', 'runtime-data', 'unrelated']);
}));

test('staged Python ships bytecode that does not depend on file times or build paths', () => fixture(root => {
  fs.writeFileSync(path.join(root, 'src/app.py'), 'def view():\n    pass\n');
  fs.writeFileSync(path.join(root, 'src/template.py'), 'class {{ name }}:\n');
  const result = run(root, 'success', {
    ...process.env, PYTHONOPTIMIZE: '2', PYTHONPYCACHEPREFIX: path.join(root, 'elsewhere')
  });
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stderr, /could not be compiled to bytecode/);
  const cache = path.join(root, '.stage/backend/src/__pycache__');
  const [name, ...rest] = fs.readdirSync(cache);
  assert.match(name, /^app\.[^.]+\.pyc$/);
  assert.deepEqual(rest, []);
  const bytecode = fs.readFileSync(path.join(cache, name));
  // PEP 552 flags: hash-based and not checked against the source.
  assert.equal(bytecode.readUInt32LE(4), 1);
  assert.equal(bytecode.includes('.backend-build-'), false);
}));

function interrupt(root, point) {
  const result = run(root, point);
  assert.ifError(result.error);
  assert.ok(result.signal === 'SIGKILL' || (process.platform === 'win32' && result.status !== 0));
  assert.match(fs.readFileSync(path.join(root, 'trace'), 'utf8'), /interrupted after rename/);
}

test('staging restores the previous backend before a rebuild that fails', () => fixture(root => {
  interrupt(root, 'interrupt-cutover');
  assert.equal(fs.existsSync(path.join(root, '.stage/backend')), false);
  const failed = run(root, 'download');
  assert.equal(failed.status, 7, failed.stderr);
  assert.equal(fs.readFileSync(path.join(root, '.stage/backend/last-success'), 'utf8'), 'old-backend');
  assert.equal(fs.readFileSync(path.join(root, '.stage/runtime-data/sentinel'), 'utf8'), 'runtime-data');
}));

test('staging keeps the new backend when interrupted after promotion', () => fixture(root => {
  interrupt(root, 'interrupt-published');
  const failed = run(root, 'download');
  assert.equal(failed.status, 7, failed.stderr);
  assert.equal(fs.readFileSync(path.join(root, '.stage/backend/manage.py'), 'utf8'), 'new-manage');
  assert.equal(fs.existsSync(path.join(root, '.stage/.backend-previous')), false);
}));

test('staging cannot recover while another publisher owns the cutover', () => fixture(root => {
  const result = run(root, 'concurrent-cutover');
  assert.equal(result.status, 0, result.stderr);
  assert.equal(fs.readFileSync(path.join(root, '.stage/backend/manage.py'), 'utf8'), 'new-manage');
}));

for (const built of [false, true]) {
  test(`scratch cleanup failure after ${built ? 'promotion' : 'build failure'}`, () => fixture(root => {
    const result = run(root, built ? 'success-cleanup' : 'download-cleanup');
    const stage = path.join(root, '.stage');
    const scratch = fs.readdirSync(stage).find(name => name.startsWith('.backend-build-'));
    assert.ok(scratch);
    assert.equal(result.status, built ? 1 : 7, result.stderr);
    assert.doesNotMatch(result.stdout, /Staged backend bundle/);
    const diagnostics = result.stderr.trim().split('\n');
    const cleanup = diagnostics.at(-1);
    assert.ok(cleanup.includes(path.join(stage, scratch)), result.stderr);
    assert.match(cleanup, /injected scratch removal failure/);
    if (built) {
      assert.ok(cleanup.includes(`Backend promoted at ${path.join(stage, 'backend')}`));
      assert.equal(fs.readFileSync(path.join(stage, 'backend/manage.py'), 'utf8'), 'new-manage');
    } else {
      assert.equal(diagnostics.length, 2);
      assert.match(diagnostics[0], /failed with exit status 7/);
      assert.equal(fs.readFileSync(path.join(stage, 'backend/last-success'), 'utf8'), 'old-backend');
    }
    assert.doesNotMatch(result.stderr, /\n\s+at /);
  }));
}
