'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {spawnSync} = require('node:child_process');
const {PROMPT, tempHome, buildIndex, writeSkill} = require('./support/hook-fixture.cjs');
const hook = require('../src/fastskillretrieval/assets/fsr-hook.cjs');
const release = require('../scripts/release_eval.cjs');

const SCRIPTS = path.join(__dirname, '..', 'scripts');
const python = ['python', 'python3'].find(name => spawnSync(name, ['-V']).status === 0);

function fixture(t) {
  const home = tempHome(t);
  buildIndex(home, [{name: 'k8s-review'}, {name: 'agent--ingress', kind: 'agent'}]);
  writeSkill(home, 'k8s-review', 'Check the ingress rules.');
  writeSkill(home, 'agent--ingress', 'never injected', 'description: Reviews ingress');
  return home;
}

function caseItem(id, prompt, groups) {
  return {id, family: `f-${id}`, lang: 'en', origin: 'synthetic', split: 'dev', prompt,
    request: ['negative', 'single', 'compound'][Math.min(groups.length, 2)], groups,
    allow_shared: false, exclusions: [], segment: 'unclassified', rationale: 'r', criterion: 'c'};
}

function caseSet(cases) {
  return {version: 2, kind: 'cases',
    set: {id: 's', split: 'dev', consulted: false, client: 'claude', catalog: 'c'}, cases};
}

function shownHits(names) {
  return names.map(([name, kind]) => ({name, kind, id: name, staged: name}));
}

function render(home, shown, env) {
  let delivery;
  const out = hook.renderHits(home, 'claude', shown.map(s => ({...s})), {}, env,
    value => { delivery = value; });
  return {text: out.hookSpecificOutput.additionalContext, delivery};
}

test('a name cut out of the delivered text is not visible', t => {
  const home = tempHome(t);
  const long = letter => letter.repeat(500);
  const shown = shownHits([[long('a'), 'skill'], [long('b'), 'skill'], [long('c'), 'skill']]);
  const {text, delivery} = render(home, shown, {FSR_INJECT_LIMIT: '1000'});
  assert.equal(delivery.capped, true);
  const visible = release.visibleResources(text, shown, delivery);
  assert.deepEqual(visible.map(v => v.id), [long('a')]);
});

test('described agents, partial bodies and absent bodies are recorded as such', t => {
  const home = fixture(t);
  writeSkill(home, 'big', 'x'.repeat(900));
  const shown = shownHits([['agent--ingress', 'agent'], ['big', 'skill']]);
  shown[1].matched = shown[1].terms = 4;
  const {text, delivery} = render(home, shown, {FSR_BODY_LIMIT: '500'});
  assert.deepEqual(release.visibleResources(text, shown, delivery), [
    {id: 'agent--ingress', kind: 'agent', body: 'none', described: true},
    {id: 'big', kind: 'skill', body: 'partial', described: false},
  ]);
});

test('an unreadable format is an error, never an empty answer', () => {
  const delivery = {bodies: [], capped: false};
  const shown = shownHits([['one', 'skill']]);
  assert.throws(() => release.visibleResources('something else', shown, delivery), /format/);
  const renamed = 'installed tools possibly relevant to this request (use only if they fit): x';
  assert.throws(() => release.visibleResources(renamed, shown, delivery), /format/);
  assert.deepEqual(release.visibleResources('', shown, delivery), []);
});

test('a timeout is a failed row, also on a negative', t => {
  const env = release.hookEnv(fixture(t), {});
  const row = release.evaluateCase(caseItem('n', 'unrelated words here', []),
    {env, timeoutMs: 1});
  assert.equal(row.status, 'timeout');
  const summary = release.summarize([caseItem('n', 'x', [])], [row]);
  assert.equal(summary.en.errors, 1);
});

test('a broken index is an error, not an abstention', t => {
  const env = release.hookEnv(tempHome(t), {});
  const row = release.evaluateCase(caseItem('n', PROMPT, []), {env});
  assert.deepEqual([row.status, row.error], ['error', 'no_capture']);
});

test('one resource cannot complete two groups', () => {
  assert.equal(release.covered([['x', 'y'], ['x']], new Set(['x']), false), false);
  assert.equal(release.covered([['x', 'y'], ['x']], new Set(['x']), true), true);
  assert.equal(release.covered([['x', 'y'], ['x']], new Set(['x', 'y']), false), true);
});

test('case sets are rejected before the run', () => {
  const two = (a, b) => caseSet([{...caseItem('a', 'p a', []), ...a},
    {...caseItem('b', 'p b', []), ...b}]);
  assert.throws(() => release.rejectCases(two({}, {prompt: ' P  A '})), /duplicate/);
  assert.throws(() => release.rejectCases(two({}, {id: 'a'})), /duplicate/);
  assert.throws(() => release.rejectCases(two({family: 'f'}, {family: 'f', split: 'pilot'})),
    /partitions/);
  const blind = two({}, {});
  blind.set = {...blind.set, split: 'blind', consulted: true};
  assert.throws(() => release.rejectCases(blind), /consulted/);
  release.rejectCases(two({}, {}));
});

test('--env cannot undo the isolation', () => {
  const base = ['--cases', 'c', '--home', 'h', '--out', 'o'];
  for (const key of ['FSR_HOME', 'FSR_LEARNING_MODE', 'FSR_MODE']) {
    assert.throws(() => release.parseArgs([...base, '--env', `${key}=x`]), /cannot set/);
  }
  assert.deepEqual(release.parseArgs([...base, '--env', 'FSR_UI=off']).env, {FSR_UI: 'off'});
});

test('end to end: the real hook, then the Python verifier accepts the report', t => {
  const home = fixture(t);
  const dir = tempHome(t);
  const casesFile = path.join(dir, 'cases.json');
  const out = path.join(dir, 'report.json');
  fs.writeFileSync(casesFile, JSON.stringify(caseSet([
    caseItem('one', PROMPT, [['k8s-review']]),
    caseItem('two', `please ${PROMPT}`, [['k8s-review'], ['agent--ingress']]),
    caseItem('none', 'bake a chocolate cake', []),
  ])));
  const child = spawnSync(process.execPath, [path.join(SCRIPTS, 'release_eval.cjs'),
    '--cases', casesFile, '--home', home, '--out', out, '--env', 'FSR_INTENT_MODE=off'],
  {encoding: 'utf8', env: {...process.env, FSR_INJECT_BODY: 'off'}});
  assert.equal(child.status, 0, child.stderr);
  const text = fs.readFileSync(out, 'utf8');
  const report = JSON.parse(text);
  assert.ok(!text.includes(home) && !text.includes('chocolate'));
  assert.equal(report.summary.en.complete, 1);
  assert.equal(report.summary.en.false_positives, 0);
  // The inherited FSR_INJECT_BODY=off was removed: the body is delivered.
  assert.equal(report.rows[0].visible.find(v => v.id === 'k8s-review').body, 'full');
  assert.ok(!fs.existsSync(path.join(home, 'sessions')));
  const gate = spawnSync(python, [path.join(SCRIPTS, 'release_gate.py'),
    '--cases', casesFile, '--report', out, '--json'], {encoding: 'utf8'});
  assert.equal(gate.status, 0, gate.stdout + gate.stderr);
  assert.equal(JSON.parse(gate.stdout).outcome, 'descriptive');
});
