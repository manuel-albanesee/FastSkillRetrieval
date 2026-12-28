'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {PROMPT, tempHome, buildIndex, writeSkill} = require('./support/hook-fixture.cjs');
const bench = require('../scripts/latency_bench.cjs');

function fixture(t) {
  const home = tempHome(t);
  buildIndex(home, [{name: 'k8s-review'}]);
  writeSkill(home, 'k8s-review', 'Check the ingress rules.');
  return home;
}

const PROMPTS = [PROMPT, 'zzz nothing matches this'];
const options = (home, extra) => ({home, prompts: PROMPTS, n: 4, turns: 2, ...extra});

// A stand-in for the hook, to provoke the failures the real one hides.
function fakeEntry(t, body) {
  const file = path.join(tempHome(t), 'fake.cjs');
  fs.writeFileSync(file, body);
  return file;
}

test('percentiles are nearest rank', () => {
  const values = Array.from({length: 200}, (_, i) => 200 - i);
  assert.deepEqual([0.5, 0.95, 0.99].map(q => bench.percentile(values, q)), [100, 190, 198]);
  assert.equal(bench.percentile([7], 0.99), 7);
  assert.equal(bench.percentile([], 0.5), null);
});

// AC-09
test('both series are timed, described and written without prompts or changes to the home', t => {
  const home = fixture(t);
  const before = fs.readdirSync(home, {recursive: true}).sort();
  const report = bench.run(options(home));
  assert.equal(report.valid, true);
  assert.equal(report.reference_run, false);
  assert.equal(report.meta.catalog_size, 301);
  assert.match(report.meta.fingerprints.registry, /^[0-9a-f]{64}$/);
  assert.equal(report.meta.node, process.version);
  for (const name of ['single', 'multi']) {
    const series = report.series[name];
    assert.deepEqual([series.n, series.errors, series.timeouts], [4, 0, 0]);
    assert.ok(series.p50 > 0 && series.p50 <= series.p95 && series.p95 <= series.p99);
  }
  assert.deepEqual(report.samples.single.map(s => s.session), [0, 1, 2, 3]);
  assert.deepEqual(report.samples.multi.map(s => [s.session, s.turn]),
    [[0, 0], [0, 1], [1, 0], [1, 1]]);
  assert.ok(!JSON.stringify(report).includes(PROMPT));
  assert.deepEqual(fs.readdirSync(home, {recursive: true}).sort(), before);
});

test('each request carries a session id and the sessions live in a temporary home', t => {
  const log = path.join(tempHome(t), 'seen.txt');
  const entry = fakeEntry(t, `const fs = require('node:fs');
    const event = JSON.parse(fs.readFileSync(0, 'utf8'));
    fs.appendFileSync(${JSON.stringify(log)},
      event.session_id + ' ' + process.env.FSR_HOME + ' ' + process.env.HOME + '\\n');
    console.log('{}');`);
  const home = fixture(t);
  assert.equal(bench.run(options(home, {entry})).valid, true);
  const seen = fs.readFileSync(log, 'utf8').trim().split('\n').map(line => line.split(' '));
  assert.deepEqual(seen.map(row => row[0]), ['lb-single-0', 'lb-single-1', 'lb-single-2',
    'lb-single-3', 'lb-multi-0', 'lb-multi-0', 'lb-multi-1', 'lb-multi-1']);
  for (const [, used, user] of seen) {
    assert.notEqual(used, home);
    assert.equal(user, used);
    assert.equal(fs.existsSync(used), false);
  }
});

// AC-10
for (const [name, body, reason] of [
  ['a crash', 'process.exit(3);', 'exit:3'],
  ['an empty answer where the hook has one', '', 'silent_failure'],
  ['unreadable output', "console.log('not json');", 'bad_output'],
]) {
  test(`${name} is counted and the run has no percentiles`, t => {
    const report = bench.run(options(fixture(t), {entry: fakeEntry(t, body)}));
    assert.equal(report.valid, false);
    const series = report.series.single;
    assert.equal(series.n, 4);
    assert.ok(series.errors > 0 && series.reasons[reason] === series.errors);
    assert.deepEqual([series.p50, series.p95, series.p99], [null, null, null]);
  });
}

test('a timeout is counted apart and is never dropped', t => {
  const entry = fakeEntry(t, 'setTimeout(() => {}, 5000);');
  const report = bench.run(options(fixture(t), {entry, n: 1, timeoutMs: 200}));
  assert.equal(report.valid, false);
  assert.deepEqual([report.series.single.n, report.series.single.timeouts], [1, 1]);
  assert.equal(report.samples.single[0].status, 'timeout');
});

test('a broken index invalidates the run before any percentile', t => {
  const home = fixture(t);
  fs.writeFileSync(path.join(home, 'index', 'claude', 'sources.json'), '{');
  fs.writeFileSync(path.join(home, 'index', 'claude', 'registry.sqlite3'), 'not a database');
  const report = bench.run(options(home));
  assert.equal(report.valid, false);
  assert.ok(report.preflight_errors.length > 0);
  assert.equal(report.series.single.p95, null);
});

// AC-11
test('blocks cover the same samples once, without splitting a session', t => {
  const home = fixture(t);
  const blocks = [1, 2].map(block => bench.run(options(home, {block, blocks: 2})));
  assert.deepEqual(blocks[0].samples.multi.map(s => s.i), [0, 1]);
  assert.deepEqual(blocks[1].samples.multi.map(s => s.i), [2, 3]);
  assert.deepEqual(blocks[1].samples.single.map(s => s.i), [1, 3]);
  assert.equal(blocks[0].valid, false);
  assert.deepEqual(blocks[0].problems, ['incomplete']);
  const merged = bench.merge(blocks);
  assert.equal(merged.valid, true);
  assert.equal(merged.series.multi.n, 4);
  assert.ok(merged.series.multi.p99 > 0);
  assert.equal(bench.merge([blocks[0]]).valid, false);
  assert.equal(bench.merge([blocks[0], blocks[0], blocks[1]]).valid, false);
});

test('blocks from different machines or catalogs are not merged', t => {
  const home = fixture(t);
  const first = bench.run(options(home, {block: 1, blocks: 2}));
  const second = bench.run(options(home, {block: 2, blocks: 2}));
  second.meta.fingerprints = {...second.meta.fingerprints, registry: '0'};
  assert.deepEqual(bench.merge([first, second]).problems, ['different_configuration']);
});

// AC-12
test('the optional phase profile runs apart from the measured process', t => {
  const report = bench.run(options(fixture(t), {profile: 2}));
  assert.equal(report.valid, true);
  for (const phase of ['node_start', 'hook_load', 'sqlite_open', 'sources', 'taxonomy',
    'intent', 'rendering']) {
    assert.equal(report.phases[phase].n, 2, phase);
    assert.ok(report.phases[phase].p50 >= 0, phase);
  }
  assert.equal(bench.run(options(fixture(t))).phases, null);
});

test('the command line defaults to 1000 samples and refuses to redirect the home', () => {
  const parsed = bench.parseArgs(['--home', 'h', '--out', 'o', '--block', '2/4', '--env', 'FSR_BODY=1']);
  assert.deepEqual([parsed.n, parsed.turns, parsed.block, parsed.blocks], [1000, 10, 2, 4]);
  assert.deepEqual(parsed.env, {FSR_BODY: '1'});
  for (const argv of [['--out', 'o'], ['--home', 'h'], ['--home', 'h', '--out', 'o', '--n', '0'],
    ['--home', 'h', '--out', 'o', '--block', '3/2'],
    ['--home', 'h', '--out', 'o', '--env', 'FSR_HOME=/x'], ['--home', 'h', '--what', '1']]) {
    assert.throws(() => bench.parseArgs(argv), undefined, argv.join(' '));
  }
});

test('main writes the report and exits non-zero on an invalid run', t => {
  const home = fixture(t);
  const dir = tempHome(t);
  const cases = path.join(dir, 'cases.json');
  fs.writeFileSync(cases, JSON.stringify({cases: PROMPTS.map(prompt => ({prompt}))}));
  const out = path.join(dir, 'r.json');
  const argv = ['--home', home, '--out', out, '--n', '2', '--cases', cases, '--block', '1/2'];
  assert.equal(bench.main(argv), 1);
  const second = path.join(dir, 's.json');
  argv.splice(3, 1, second);
  argv[argv.length - 1] = '2/2';
  assert.equal(bench.main(argv), 1);
  const merged = path.join(dir, 'm.json');
  assert.equal(bench.main(['--merge', out, '--merge', second, '--out', merged]), 0);
  assert.equal(JSON.parse(fs.readFileSync(merged, 'utf8')).series.single.n, 2);
});

test('the directory of --out is created', t => {
  const dir = tempHome(t);
  const cases = path.join(dir, 'cases.json');
  fs.writeFileSync(cases, JSON.stringify({cases: PROMPTS.map(prompt => ({prompt}))}));
  const out = path.join(dir, 'reports', 'deep', 'r.json');
  assert.equal(bench.main(['--home', fixture(t), '--out', out, '--n', '2', '--cases', cases]), 0);
  assert.equal(JSON.parse(fs.readFileSync(out, 'utf8')).series.single.n, 2);
});

test('an --out that cannot be written is refused before anything is measured', t => {
  const dir = tempHome(t);
  const file = path.join(dir, 'file');
  fs.writeFileSync(file, 'kept');
  // The home does not exist: reaching the measurement would fail with its ENOENT instead.
  const home = path.join(dir, 'no-home');
  // Windows may open a directory for appending without an error: simulate it everywhere.
  const open = fs.openSync;
  t.mock.method(fs, 'openSync', (target, ...rest) =>
    open(target === dir ? os.devNull : target, ...rest));
  for (const out of [path.join(file, 'r.json'), dir]) {
    assert.throws(() => bench.main(['--home', home, '--out', out]),
      error => ['EEXIST', 'ENOTDIR', 'EISDIR'].includes(error.code), out);
  }
  assert.equal(fs.readFileSync(file, 'utf8'), 'kept');
});
