'use strict';

// Boundaries of the hook that a user can observe: what another project may see, which index is read, what is
// delivered and what a broken state costs.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {spawnSync} = require('node:child_process');
const {ASSETS, PROMPT, tempHome, buildIndex, withDb, openIndex, writeSkill, addFacets, addTypes}
  = require('./support/hook-fixture.cjs');

const HOOK = path.join(ASSETS, 'fsr-hook.cjs');
const {run, start, search, diagnose} = require(HOOK);
const {resolveGeneration, resolveIndexProfile} = require(path.join(ASSETS, 'fsr-index-profile.cjs'));
const GEN = 'a'.repeat(12);

// A link to a folder is a junction on Windows, which needs no privilege; POSIX ignores the type.
const symlink = (target, file) =>
  fs.symlinkSync(target, file, fs.statSync(target).isDirectory() ? 'junction' : 'file');

// Moves a file or folder aside and leaves a link to it in its place.
function linked(file) {
  fs.renameSync(file, `${file}.real`);
  symlink(`${file}.real`, file);
}

function capture(home, prompt, env = {}, event = {}) {
  let snapshot;
  const out = run({prompt, ...event}, 'claude', {FSR_HOME: home, ...env}, value => { snapshot = value; });
  return {out, text: out?.hookSpecificOutput.additionalContext ?? '', snapshot};
}

// The hook as Claude Code runs it: event on stdin, JSON or nothing on stdout.
function hook(home, event, env = {}, agent = 'claude') {
  const clean = Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.startsWith('FSR_')));
  const proc = spawnSync(process.execPath, [HOOK, agent], {input: JSON.stringify(event), encoding: 'utf8',
    env: {...clean, FSR_HOME: home, ...env}, timeout: 20000});
  assert.equal(proc.status, 0, proc.stderr || String(proc.signal));
  return proc.stdout ? JSON.parse(proc.stdout) : null;
}

const context = out => out?.hookSpecificOutput?.additionalContext ?? '';

function scope(file, root, names) {
  withDb(file, db => {
    db.exec('CREATE TABLE fsr_project_scope(name TEXT, root TEXT)');
    const insert = db.prepare('INSERT INTO fsr_project_scope VALUES (?,?)');
    for (const name of names) insert.run(name, root);
  });
}

// <home>/g/claude/<generation> holding its own index and staged sources, published by current.json.
function publish(home, rows) {
  const root = path.join(home, 'g', 'claude');
  const active = path.join(root, GEN);
  const registry = buildIndex(active, rows);
  fs.mkdirSync(path.join(active, 'sources', 'claude'), {recursive: true});
  fs.writeFileSync(path.join(path.dirname(registry), 'index.json'), '{}');
  fs.writeFileSync(path.join(root, 'current.json'), JSON.stringify({version: 1, generation: GEN}));
  return {root, active, registry, pointer: path.join(root, 'current.json')};
}

// A distilled index of `project` that is selected, and whose lookup then fails when `broken`.
function distilled(project, rows, {broken = false} = {}) {
  const root = path.join(project, '.fsr', 'experimental-index');
  const active = path.join(root, 'g', GEN);
  const registry = buildIndex(active, rows);
  const dir = path.dirname(registry);
  fs.mkdirSync(path.join(project, '.git'), {recursive: true});
  fs.mkdirSync(path.join(active, 'sources', 'claude'), {recursive: true});
  fs.writeFileSync(path.join(root, 'current.json'), JSON.stringify({version: 1, generation: GEN}));
  fs.writeFileSync(path.join(dir, 'index.json'), JSON.stringify({generation: GEN, signature: 'b'.repeat(64)}));
  fs.writeFileSync(path.join(dir, 'distilled-cues.json'), '{}');
  if (broken) withDb(registry, db => db.exec('CREATE TABLE fsr_project_scope(other TEXT)'));
  return {root, active, dir, registry};
}

// ---- Project isolation ---------------------------------------------------------------------------------------

test('what belongs to one project is delivered inside it and nowhere else', t => {
  const home = tempHome(t);
  const project = fs.realpathSync(tempHome(t));
  const outside = fs.realpathSync(tempHome(t));
  const file = buildIndex(home, [{name: 'private-skill'}, {name: 'shared-skill'}]);
  scope(file, project, ['private-skill']);
  fs.mkdirSync(path.join(project, 'sub'));
  for (const cwd of [project, path.join(project, 'sub')]) {
    assert.match(context(run({prompt: PROMPT, cwd}, 'claude', {FSR_HOME: home})), /private-skill/, cwd);
  }
  for (const cwd of [outside, path.join(outside, 'gone'), 'relative', undefined]) {
    const text = context(run({prompt: PROMPT, cwd}, 'claude', {FSR_HOME: home}));
    assert.match(text, /shared-skill/);
    assert.doesNotMatch(text, /private-skill/, String(cwd));
  }
});

test('the banner counts enabled resources by kind, without those of another project', t => {
  const home = tempHome(t);
  const project = fs.realpathSync(tempHome(t));
  const file = buildIndex(home, [{name: 's1'}, {name: 'agent--a1'}, {name: 'agent--a2'}, {name: 'cmd--c1'},
    {name: 'agent--mine'}, {name: 'cmd--mine'}]);
  const sourcesFile = path.join(path.dirname(file), 'sources.json');
  const sources = JSON.parse(fs.readFileSync(sourcesFile, 'utf8'));
  for (const name of ['agent--a1', 'agent--a2', 'agent--mine']) sources[name].kind = 'agent';
  for (const name of ['cmd--c1', 'cmd--mine']) sources[name].kind = 'command';
  sources.gone = null;
  sources.other = {kind: 'plugin', name: 'other'};
  fs.writeFileSync(sourcesFile, JSON.stringify(sources));
  scope(file, project, ['agent--mine', 'cmd--mine']);
  const banner = cwd => start({cwd}, 'claude', {FSR_HOME: home}).systemMessage;
  // 300 filler skills and s1.
  assert.match(banner(tempHome(t)), /301 skills · 2 agents · 1 commands/);
  assert.match(banner(project), /301 skills · 3 agents · 2 commands/);
});

test('a generation serves only regular staged files, never a link leading out of it', t => {
  const home = tempHome(t);
  const {active} = publish(home, [{name: 'linked'}, {name: 'agent--spy', kind: 'agent'}]);
  const secret = path.join(tempHome(t), 'secret.md');
  fs.writeFileSync(secret, '---\ndescription: TOPSECRET-DESCRIPTION\n---\nTOPSECRET-BODY');
  for (const name of ['linked', 'agent--spy']) {
    fs.mkdirSync(path.join(active, 'sources', 'claude', name));
    symlink(secret, path.join(active, 'sources', 'claude', name, 'SKILL.md'));
  }
  const {text, snapshot} = capture(home, PROMPT, {FSR_CANDIDATE_MODE: 'shadow'});
  assert.match(text, /linked/);
  assert.doesNotMatch(text, /TOPSECRET/);
  assert.doesNotMatch(JSON.stringify(snapshot), /TOPSECRET/);
});

// ---- Which index is read -------------------------------------------------------------------------------------

test('a generation is used only when every part of it is the regular file or folder it should be', t => {
  const outcome = damage => {
    const home = tempHome(t);
    const layout = publish(home, [{name: 'x'}]);
    damage?.(layout, home);
    const resolved = resolveGeneration(home, 'claude');
    assert.ok(resolved === home || resolved === layout.active, resolved);
    return resolved === home ? 'legacy' : 'generation';
  };
  assert.equal(outcome(), 'generation');
  const folder = l => path.join(l.active, 'index', 'claude');
  const parts = {
    g: (l, home) => path.join(home, 'g'),
    agentRoot: l => l.root,
    pointer: l => l.pointer,
    active: l => l.active,
    index: l => path.join(l.active, 'index'),
    sources: l => path.join(l.active, 'sources'),
    folder,
    agentSources: l => path.join(l.active, 'sources', 'claude'),
    summary: l => path.join(folder(l), 'index.json'),
    sourceMap: l => path.join(folder(l), 'sources.json'),
    registry: l => l.registry,
  };
  for (const [label, part] of Object.entries(parts)) {
    assert.equal(outcome((l, home) => linked(part(l, home))), 'legacy', label);
  }
  for (const suffix of ['-wal', '-shm', '-journal']) {
    assert.equal(outcome(l => symlink(l.pointer, l.registry + suffix)), 'legacy', suffix);
  }
  for (const state of [{version: 2, generation: GEN}, {version: 1, generation: '../elsewhere'},
    {version: 1}, null]) {
    assert.equal(outcome(l => fs.writeFileSync(l.pointer, JSON.stringify(state))), 'legacy', JSON.stringify(state));
  }
});

test('a distilled index is selected only when its pointer, files and summary agree', t => {
  const outcome = damage => {
    const home = tempHome(t);
    const project = fs.realpathSync(tempHome(t));
    const layout = distilled(project, [{name: 'x'}]);
    damage?.(layout, project);
    return resolveIndexProfile(home, 'claude', {cwd: project}, {FSR_DISTILLED_INDEX: '1'}).profile;
  };
  const write = (file, value) => fs.writeFileSync(file, JSON.stringify(value));
  assert.equal(outcome(), 'distilled');
  assert.equal(outcome((l, project) => linked(path.join(project, '.fsr'))), 'base', '.fsr link');
  assert.equal(outcome(l => linked(l.root)), 'base', 'root link');
  assert.equal(outcome(l => linked(path.join(l.root, 'current.json'))), 'base', 'pointer link');
  const summary = l => path.join(l.dir, 'index.json');
  const signature = 'b'.repeat(64);
  for (const value of [null, {generation: 'c'.repeat(12), signature}, {generation: GEN, signature: 'short'},
    {generation: GEN}]) {
    assert.equal(outcome(l => write(summary(l), value)), 'base', JSON.stringify(value));
  }
  for (const value of [null, [], 'text']) {
    assert.equal(outcome(l => write(path.join(l.dir, 'sources.json'), value)), 'base', JSON.stringify(value));
  }
});

test('a generation that cannot be opened leaves the legacy index', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'legacy-skill'}]);
  const {registry} = publish(home, [{name: 'generation-skill'}]);
  assert.match(context(hook(home, {prompt: PROMPT})), /generation-skill/);
  fs.writeFileSync(registry, 'not a database '.repeat(100));
  assert.match(context(hook(home, {prompt: PROMPT})), /legacy-skill/);
  assert.match(hook(home, {hook_event_name: 'SessionStart'}).systemMessage, /301 skills/);
});

test('a distilled index that cannot be opened leaves the published generation, not the legacy one', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'legacy-skill'}]);
  publish(home, [{name: 'generation-skill'}, {name: 'generation-two'}]);
  const project = fs.realpathSync(tempHome(t));
  distilled(project, [{name: 'distilled-skill'}], {broken: true});
  const env = {FSR_DISTILLED_INDEX: '1'};
  const text = context(hook(home, {prompt: PROMPT, cwd: project}, env));
  assert.match(text, /generation-skill/);
  assert.doesNotMatch(text, /legacy-skill/);
  // The banner steps back the same way: 302 rows in the generation, 301 in the legacy index.
  const banner = hook(home, {hook_event_name: 'SessionStart', cwd: project}, env).systemMessage;
  assert.match(banner, /^FastSkillRetrieval ready:/);
  assert.match(banner, /302 skills/);
});

test('a lookup never creates a registry that is not there', t => {
  const home = tempHome(t);
  const dir = path.join(home, 'index', 'claude');
  fs.mkdirSync(dir, {recursive: true});
  assert.equal(run({prompt: PROMPT}, 'claude', {FSR_HOME: home}), null);
  assert.deepEqual(fs.readdirSync(dir), []);
});

test('diagnose reports nothing when the index cannot be reopened', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'x'}]);
  const sqlite = require('node:sqlite');
  const Real = sqlite.DatabaseSync;
  let opened = 0;
  t.after(() => { sqlite.DatabaseSync = Real; });
  sqlite.DatabaseSync = function (...args) {
    if (++opened > 1) throw new Error('gone');
    return new Real(...args);
  };
  assert.deepEqual(diagnose({prompt: PROMPT}, 'claude', {FSR_HOME: home}), []);
  assert.equal(opened, 2);
});

// ---- Session start and learning commands ---------------------------------------------------------------------

test('the learning tip follows the agent and the collection setting', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'x'}]);
  const codex = path.join(home, 'index', 'codex');
  fs.cpSync(path.join(home, 'index', 'claude'), codex, {recursive: true});
  const tip = (agent, mode) => {
    const message = start({}, agent, {FSR_HOME: home, FSR_LEARNING_MODE: mode}).systemMessage;
    assert.match(message, /^FastSkillRetrieval ready:\n/);
    return message.includes('/fsr-learn-auto');
  };
  assert.equal(tip('claude', 'collect'), true);
  assert.equal(tip('claude', undefined), false);
  assert.equal(tip('claude', 'off'), false);
  assert.equal(tip('codex', 'collect'), false);
});

test('a learning command without collection is answered; anything else is searched', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'x'}]);
  fs.cpSync(path.join(home, 'index', 'claude'), path.join(home, 'index', 'codex'), {recursive: true});
  const off = /disattivata/;
  assert.match(context(hook(home, {prompt: '/fsr-learn-auto'})), off);
  assert.match(context(hook(home, {hook_event_name: 'UserPromptSubmit', prompt: ' /fsr-learn-manual '})), off);
  assert.equal(hook(home, {prompt: '/fsr-learn-auto'}, {FSR_MODE: 'off'}), null);
  assert.equal(hook(home, {prompt: '/fsr-learn-auto'}, {}, 'codex'), null);
  // An event without a name is a prompt; other events are not searched.
  assert.match(context(hook(home, {prompt: PROMPT})), /x \(skill\)/);
  assert.equal(hook(home, {hook_event_name: 'Stop', prompt: PROMPT}), null);
});

test('broken learning storage costs a warning, never the retrieval of a prompt', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'x'}]);
  fs.writeFileSync(path.join(home, 'learning'), 'a file where the folder should be');
  const env = {FSR_LEARNING_MODE: 'collect'};
  const warning = /^FSR: local learning storage unavailable \([A-Z_]+\)\.$/m;
  for (const name of [undefined, 'UserPromptSubmit']) {
    const out = hook(home, {hook_event_name: name, session_id: 's', prompt: PROMPT}, env);
    assert.match(context(out), /x \(skill\)/, String(name));
    assert.match(out.systemMessage, warning);
  }
  const stop = hook(home, {hook_event_name: 'Stop', session_id: 's', prompt: PROMPT}, env);
  assert.equal(context(stop), '');
  assert.match(stop.systemMessage, warning);
});

// ---- Selection and delivery ----------------------------------------------------------------------------------

test('a body of one character is injected once per session', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'tiny'}]);
  writeSkill(home, 'tiny', 'Z');
  const ask = () => context(run({prompt: PROMPT, session_id: 's1'}, 'claude', {FSR_HOME: home}));
  assert.match(ask(), /--- skill tiny .*---\nZ/);
  assert.doesNotMatch(ask(), /--- skill tiny/);
});

test('the diagnostics keep the description of each candidate and no forecast nobody asked for', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'x'}]);
  const {snapshot} = capture(home, PROMPT);
  assert.equal(snapshot.candidates[0].description, PROMPT);
  assert.equal('candidate_shadow' in snapshot, false);
});

// One Go resource with facets and types: a request naming only the language is partially scoped.
function partialHome(t) {
  const home = tempHome(t);
  const file = buildIndex(home, [{name: 'go-review', text: 'golang service code review'}]);
  addTypes(file);
  addFacets(file, [['technology', 'go', 'go-review', 'skill', 'name']]);
  writeSkill(home, 'go-review', 'GO-BODY');
  return home;
}

test('a partial facet match lists names only, unless told to apply it or not to use it', t => {
  const home = partialHome(t);
  const ask = env => capture(home, 'golang service code', env);
  const names = ask({});
  assert.equal(names.snapshot.coding_taxonomy.partial.mode, 'names');
  assert.match(names.text, /go-review/);
  assert.doesNotMatch(names.text, /GO-BODY/);
  assert.match(ask({FSR_CODING_FALLBACK: 'apply'}).text, /GO-BODY/);
  for (const env of [{FSR_CODING_FALLBACK: 'off'}, {FSR_CODING_FALLBACK: ''}, {FSR_MODE: 'suggest'}]) {
    assert.equal(ask(env).snapshot.coding_taxonomy.partial, undefined, JSON.stringify(env));
  }
  const forecast = ask({FSR_CODING_FALLBACK: 'shadow'}).snapshot.coding_taxonomy.partial.shadow;
  assert.deepEqual(forecast.shown_candidates, ['go-review']);
});

test('the facets are on by default and for "all", and off for any other value', t => {
  const home = partialHome(t);
  const ask = value => capture(home, 'golang service code', value === undefined ? {} : {FSR_CODING_TAXONOMY: value});
  for (const value of [undefined, '1', 'all']) assert.ok(ask(value).snapshot.coding_taxonomy, String(value));
  for (const value of ['0', '']) {
    const off = ask(value);
    assert.equal(off.snapshot.coding_taxonomy, undefined, value);
    // Ordinary lexical retrieval: the strong hit keeps its body.
    assert.match(off.text, /GO-BODY/);
  }
});

const TWO = 'find a skill for kubernetes ingress manifest and find an agent for terraform drift report';

function clauseHome(t) {
  const home = tempHome(t);
  const file = buildIndex(home, [{name: 'kube', text: 'kubernetes ingress manifest'},
    {name: 'terra', text: 'terraform drift report'}]);
  addTypes(file);
  return home;
}

test('an empty switch turns its stage off; only an unset one takes the default', t => {
  const home = clauseHome(t);
  assert.ok(capture(home, TWO).snapshot.clause_selection);
  assert.equal(capture(home, TWO, {FSR_CLAUSE_MODE: ''}).snapshot.clause_selection, undefined);
  const typed = 'ask a command about terraform drift report';
  const file = path.join(home, 'index', 'claude', 'sources.json');
  const sources = JSON.parse(fs.readFileSync(file, 'utf8'));
  sources.terra.kind = 'command';
  fs.writeFileSync(file, JSON.stringify(sources));
  withDb(path.join(home, 'index', 'claude', 'registry.sqlite3'), db => {
    db.exec("UPDATE fsr_resource_types SET kind='command' WHERE name='terra'");
    const insert = db.prepare('INSERT INTO capabilities VALUES(?,?,?,?)');
    const fts = db.prepare('INSERT INTO capability_fts VALUES(?,?,?,?,?,?)');
    insert.run('other', 'other', 'skill', 'enabled');
    fts.run('other', 'terraform drift report terraform drift report', '', '', '', '');
  });
  assert.ok(capture(home, typed).snapshot.type_selection);
  assert.equal(capture(home, typed, {FSR_TYPE_MODE: ''}).snapshot.type_selection, undefined);
});

test('only an applied clause division narrows the text that is searched', t => {
  const home = clauseHome(t);
  const ids = (prompt, env) => capture(home, prompt, env).snapshot.shown_candidates.slice().sort();
  const negated = 'find a skill for kubernetes ingress manifest and do not use an agent for terraform drift report';
  assert.deepEqual(ids(negated, {FSR_CLAUSE_MODE: 'apply'}), ['kube']);
  assert.deepEqual(ids(negated, {FSR_CLAUSE_MODE: 'shadow'}), ['kube', 'terra']);
  assert.deepEqual(ids(negated, {FSR_CLAUSE_MODE: 'off'}), ['kube', 'terra']);
  // No skill or agent for the second action: what its words find stays in the selection.
  const open = 'find a skill for kubernetes ingress manifest and find an agent for terraform drift report';
  assert.ok(ids(open, {}).includes('terra'));
});

test('a zero translation limit given as a number turns the filter off', t => {
  const rows = [{name: 'sec', text: 'security kubernetes ingress manifest'}];
  for (let i = 1; i < 21; i++) rows.push({name: `s${i}`, text: 'security'});
  const db = openIndex(t, buildIndex(tempHome(t), rows));
  const matched = options => search(db, 'sicurezza kubernetes ingress manifest', options)
    .find(hit => hit.name === 'sec').matched;
  assert.equal(matched({}), 3);
  assert.equal(matched({maxDf: 0}), 4);
});

test('the folder catalog reports how long it took, in milliseconds', t => {
  const home = clauseHome(t);
  let now = 1000;
  t.mock.method(performance, 'now', () => (now += 2.5));
  const {snapshot} = capture(home, 'kubernetes ingress manifest', {FSR_DIRECTORY_MODE: 'apply'});
  assert.equal(snapshot.directory_catalog.ms, 2.5);
});

const FAKE_PYTHON = 'fake-python.cjs';

// The hook starts FSR_COMPOUND_PYTHON without a shell and with `-I -m`: no script is executable that way on every
// system and node refuses `-I`. So the stand-in, and only it, is handed to this node as a script.
function runFakePython(t) {
  t.mock.method(require('node:child_process'), 'spawnSync', (command, args, options) =>
    path.basename(command) === FAKE_PYTHON
      ? spawnSync(process.execPath, [command, ...args], options)
      : spawnSync(command, args, options));
}

// A stand-in for the Python side of the compound route: answers with the given names.
function compoundHome(t, names) {
  const home = tempHome(t);
  const file = buildIndex(home, [{name: 'kube', text: 'kubernetes ingress manifest'},
    {name: 'odd', text: 'nothing in common'}, {name: 'agent--terra', kind: 'agent', text: 'terraform drift report'}]);
  fs.writeFileSync(path.join(path.dirname(file), 'compound.sqlite3'), '');
  const script = path.join(home, FAKE_PYTHON);
  fs.writeFileSync(script, `process.stdout.write(${JSON.stringify(JSON.stringify({names}))});\n`);
  return {home, env: {FSR_COMPOUND_PYTHON: script}};
}

test('the compound route delivers one resource per action, scoped only when asked', t => {
  runFakePython(t);
  const prompt = 'use a skill for kubernetes ingress manifest and ask an agent for terraform drift report';
  // "odd" is chosen by the other side although no word of the clause is in it.
  for (const name of ['kube', 'odd']) {
    const {home, env} = compoundHome(t, [name, 'agent--terra']);
    for (const facets of [undefined, '0']) {
      const {snapshot} = capture(home, prompt, {...env, ...(facets && {FSR_CODING_TAXONOMY: facets})});
      assert.equal(snapshot.retrieval_route, 'compound', name);
      assert.deepEqual(snapshot.shown_candidates, [name, 'agent--terra']);
      assert.equal(snapshot.coding_taxonomy, undefined);
    }
    const scoped = capture(home, prompt, {...env, FSR_CODING_TAXONOMY: 'all'}).snapshot;
    assert.equal(scoped.retrieval_route, 'compound');
    assert.ok(scoped.coding_taxonomy);
  }
});

test('a distilled index is preferred to the published generation, which answers when there is none', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'legacy-skill'}]);
  publish(home, [{name: 'generation-skill'}]);
  const project = fs.realpathSync(tempHome(t));
  const env = {FSR_DISTILLED_INDEX: '1'};
  const ask = () => context(hook(home, {prompt: PROMPT, cwd: project}, env));
  assert.match(ask(), /generation-skill/);
  distilled(project, [{name: 'distilled-skill'}]);
  assert.match(ask(), /distilled-skill/);
});

test('storage that fails after the retrieval keeps what was retrieved, body included', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'x'}]);
  writeSkill(home, 'x', 'THE-BODY');
  const env = {FSR_LEARNING_MODE: 'collect'};
  const ask = session => hook(home, {session_id: session, prompt: PROMPT}, env);
  // The first prompt creates the storage; then recording a case starts to fail.
  assert.equal(ask('first').systemMessage?.includes('unavailable') ?? false, false);
  withDb(path.join(home, 'learning', 'reviews.sqlite3'), db => db.exec(
    "CREATE TRIGGER full BEFORE INSERT ON cases BEGIN SELECT RAISE(FAIL, 'disk full'); END"));
  const out = ask('second');
  assert.match(out.systemMessage, /local learning storage unavailable/);
  assert.match(context(out), /THE-BODY/);
});

test('the review starts only when every definition still matches its card', t => {
  const {DatabaseSync} = require('node:sqlite');
  const {workflow} = require(path.join(ASSETS, 'fsr-distillation.cjs'));
  const home = tempHome(t);
  const project = fs.realpathSync(tempHome(t));
  // Nine resources: one more than a batch, so the first cards are written before the last batch.
  const rows = Array.from({length: 9}, (_, i) => ({name: `r${i}`}));
  withDb(buildIndex(home, rows), db => db.exec("DELETE FROM capabilities WHERE name LIKE 'filler%'"));
  for (const {name} of rows) writeSkill(home, name, `body of ${name}`);
  const db = new DatabaseSync(':memory:');
  t.after(() => db.close());
  const pipeline = workflow(db, 's', home, file => new DatabaseSync(file, {readOnly: true}));
  pipeline.begin('auto', project);
  const submit = () => {
    const {batch_id: batch, sources} = pipeline.start('reviewer');
    pipeline.submit({stage: 'distill', batch_id: batch, cards: sources.map(source => ({
      id: source.id, source_sha256: source.source_sha256, summary: 's', use_when: ['u'], avoid_when: [],
      prerequisites: [], keywords: [], examples_it: ['i'], examples_en: ['e'],
    }))}, true);
    return sources.length;
  };
  assert.equal(submit(), 8);
  writeSkill(home, 'r0', 'changed after its card');
  assert.throws(submit, /è cambiata/);
  assert.equal(pipeline.active().phase, 'distill');
});
