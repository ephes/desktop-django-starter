const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const test = require('node:test');
const assert = require('node:assert/strict');

const scriptRoot = path.resolve(__dirname, '../../scripts');

function git(cwd, ...args) {
  const identity = ['-c', 'user.name=Test', '-c', 'user.email=test@example.invalid'];
  const result = spawnSync('git', [...identity, ...args], { cwd, encoding: 'utf8' });
  assert.equal(result.status, 0, result.stderr);
}

function write(root, files) {
  for (const [name, text] of Object.entries(files)) {
    fs.mkdirSync(path.dirname(path.join(root, name)), { recursive: true });
    fs.writeFileSync(path.join(root, name), text);
  }
}

function project(fn) {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'dds-stage-')));
  try {
    return fn(root);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

// One committed project as the template. Each test changes only its own copy.
const template = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'dds-stage-template-')));
test.after(() => fs.rmSync(template, { recursive: true, force: true }));
createProject(template);

function fixture(fn) {
  return project(root => {
    fs.cpSync(template, root, { recursive: true });
    fn(root);
  });
}

function createProject(root) {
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
  if (command === 'git') {
    return realSpawn(fail === 'no-git' ? 'git-is-not-installed' : command, args, options);
  }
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
    // What a build backend without ignore rules would put into the wheel.
    const inputs = fs.readdirSync(options.cwd, { recursive: true }).map(name => name.split(path.sep).join('/'));
    fs.writeFileSync(path.join(root, 'wheel-inputs'), inputs.join('\\n'));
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
  git(root, 'init', '-q');
  fs.writeFileSync(path.join(root, '.git/info/exclude'), '/.stage/\n/trace\n/wheel-inputs\n');
  git(root, 'add', '-A');
  git(root, 'commit', '-q', '--no-verify', '-m', 'Synthetic project');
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

test('staging packages only files git knows', () => fixture(root => {
  // Neither the ignore rules nor a local, not yet ignored database may leak.
  write(root, {
    '.gitignore': '.env\nlocal_settings.py\nmedia/*\n!media/seed.txt\n',
    'src/app/committed.sqlite3': 'seed',
    'src/app/media/seed.txt': 'seed',
    'src/gone.txt': 'deleted later'
  });
  git(root, 'add', '-A');
  git(root, 'commit', '-q', '--no-verify', '-m', 'Synthetic seed');
  fs.unlinkSync(path.join(root, 'src/gone.txt'));
  write(root, {
    '.env': 'secret',
    'src/app/.env': 'secret',
    'src/app/local_settings.py': 'secret',
    'src/app/media/private.txt': 'secret',
    'src/app/db.sqlite3': 'secret',
    'src/app/db.sqlite3-wal': 'secret',
    'src/app/.env.local': 'secret',
    'src/app/packaged_settings.py': 'DEBUG = False\n',
    'src/app/ünï code.txt': 'new',
    'src/app/added.sqlite3': 'secret',
    // Local use changes the committed seed; hiding that from git is common.
    'src/app/committed.sqlite3': 'secret'
  });
  git(root, 'add', 'src/app/added.sqlite3');
  git(root, 'update-index', '--assume-unchanged', 'src/app/committed.sqlite3');
  const result = run(root, 'success');
  assert.equal(result.status, 0, result.stderr);

  const staged = fs.readdirSync(path.join(root, '.stage/backend/src'), { recursive: true })
    .map(name => name.split(path.sep).join('/').normalize('NFC')).filter(name => !name.includes('__pycache__')).sort();
  assert.deepEqual(staged, [
    'app', 'app/committed.sqlite3', 'app/media', 'app/media/seed.txt',
    'app/packaged_settings.py', 'app/ünï code.txt', 'new.txt'
  ]);
  assert.equal(fs.readFileSync(path.join(root, '.stage/backend/src/app/committed.sqlite3'), 'utf8'), 'seed');
  const wheelInputs = fs.readFileSync(path.join(root, 'wheel-inputs'), 'utf8').split('\n');
  assert.ok(wheelInputs.includes('src/app/packaged_settings.py'));
  for (const name of ['.env', 'src/app/.env', 'src/app/local_settings.py', 'src/app/media/private.txt',
    'src/app/db.sqlite3', 'src/app/db.sqlite3-wal', 'src/app/.env.local', 'src/app/added.sqlite3']) {
    assert.ok(!wheelInputs.includes(name), name);
    assert.ok(result.stderr.includes(`- ${name}\n`), `${name} is not reported: ${result.stderr}`);
  }
  assert.ok(!wheelInputs.some(name => name.startsWith('.stage')));
}));

test('staging copies link contents but nothing from outside the packaged sources', { skip: process.platform === 'win32' }, () => fixture(root => {
  write(root, { '.gitignore': '.env\n', 'assets/logo.txt': 'logo', '.env': 'secret' });
  fs.symlinkSync('../assets', path.join(root, 'src/assets'));
  fs.symlinkSync('../assets/logo.txt', path.join(root, 'src/logo.txt'));
  fs.symlinkSync('../.env', path.join(root, 'src/settings.txt'));
  fs.symlinkSync(path.join(root, '.env'), path.join(root, 'src/absolute.txt'));
  fs.symlinkSync('../uploads', path.join(root, 'src/media'));
  write(root, { 'uploads/committed.txt': 'seed' });
  git(root, 'add', '-A');
  git(root, 'commit', '-q', '--no-verify', '-m', 'Synthetic links');
  write(root, { 'uploads/private.txt': 'secret' });
  const result = run(root, 'success');
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stderr, /- src\/media\n/);
  const source = path.join(root, '.stage/backend/src');
  assert.deepEqual(fs.readdirSync(source).sort(), ['assets', 'logo.txt', 'new.txt']);
  assert.ok(fs.lstatSync(path.join(source, 'logo.txt')).isFile());
  assert.ok(fs.lstatSync(path.join(source, 'assets')).isDirectory());
  assert.equal(fs.readFileSync(path.join(source, 'assets/logo.txt'), 'utf8'), 'logo');
  assert.match(result.stderr, /- src\/settings\.txt/);
  assert.match(result.stderr, /- src\/absolute\.txt/);
}));

test('staging never decrypts a committed private file but resolves LFS', () => fixture(root => {
  write(root, {
    '.gitattributes': '.env filter=crypt\nseed.sqlite3 filter=lfs\n', 'src/.env': 'cipher', 'src/seed.sqlite3': 'pointer'
  });
  git(root, 'add', '-A');
  git(root, 'commit', '-q', '--no-verify', '-m', 'Synthetic filters');
  for (const name of ['crypt', 'lfs']) git(root, 'config', `filter.${name}.smudge`, `echo ${name}-output`);
  const result = run(root, 'success');
  assert.equal(result.status, 0, result.stderr);
  const source = path.join(root, '.stage/backend/src');
  assert.equal(fs.readFileSync(path.join(source, '.env'), 'utf8'), 'cipher');
  assert.match(fs.readFileSync(path.join(source, 'seed.sqlite3'), 'utf8'), /lfs-output/);
}));

test('staging works before the first commit but ships no private file then', () => fixture(root => {
  fs.rmSync(path.join(root, '.git/refs/heads'), { recursive: true });
  fs.mkdirSync(path.join(root, '.git/refs/heads'));
  write(root, { 'src/.env': 'secret' });
  git(root, 'add', '-A');
  const result = run(root, 'success');
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(fs.readdirSync(path.join(root, '.stage/backend/src')), ['new.txt']);
  assert.match(result.stderr, /- src\/\.env/);
}));

test('staging applies the same rule inside submodules', () => fixture(root => {
  const library = path.join(root, 'src/media');
  write(library, { 'code.txt': 'code', '.gitignore': '.env\n' });
  git(library, 'init', '-q');
  git(library, 'add', '-A');
  git(library, 'commit', '-q', '--no-verify', '-m', 'Synthetic library');
  git(root, '-c', 'advice.addEmbeddedRepo=false', 'add', 'src/media');
  write(library, { '.env': 'secret', 'upload.txt': 'secret' });
  const result = run(root, 'success');
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(fs.readdirSync(path.join(root, '.stage/backend/src/media')).sort(), ['.gitignore', 'code.txt']);
  assert.match(result.stderr, /- src\/media\/\.env/);
  assert.match(result.stderr, /- src\/media\/upload\.txt/);
}));

for (const reason of ['no-git', 'no-repository', 'ignored-project']) {
  test(`staging refuses to package without git's file list: ${reason}`, () => fixture(root => {
    if (reason === 'no-repository') fs.rmSync(path.join(root, '.git'), { recursive: true });
    let project = root;
    if (reason === 'ignored-project') {
      project = path.join(root, 'ignored');
      for (const name of ['scripts', 'src', 'manage.py', 'runner.cjs']) {
        fs.cpSync(path.join(root, name), path.join(project, name), { recursive: true });
      }
      fs.writeFileSync(path.join(root, '.gitignore'), 'ignored/\n');
    }
    const result = run(project, reason);
    assert.equal(result.status, 1, result.stderr);
    assert.match(result.stderr, /Staging needs git/);
    assert.equal(fs.existsSync(path.join(project, 'trace')), false);
    if (project === root) preserved(root);
  }));
}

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
