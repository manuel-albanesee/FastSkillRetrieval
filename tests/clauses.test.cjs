'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const {DatabaseSync} = require('node:sqlite');
const {ASSETS, tempHome, buildIndex, withDb, writeSkill, addTypes} = require('./support/hook-fixture.cjs');
const {split, select} = require(path.join(ASSETS, 'fsr-clauses.cjs'));
const {compoundClauses, run} = require(path.join(ASSETS, 'fsr-hook.cjs'));

const brief = prompt => split(prompt).map(({kind, technology, negated}) => [kind, technology.join('+'), negated]);
const texts = prompt => split(prompt).map(clause => clause.text);

test('AC-01 two requests with a verb are two clauses', () => {
  assert.deepEqual(texts('Ask a Rust subagent to review ownership and suggest the command that runs the Rust tests.'),
    ['Ask a Rust subagent to review ownership', 'suggest the command that runs the Rust tests']);
  const [first, second] = split('Carica una skill sui container Docker e delega a un subagent la review del codice Python');
  assert.deepEqual(first, {text: 'Carica una skill sui container Docker', kind: 'skill', technology: ['docker'],
    action: [], negated: false, evidence: 'type'});
  assert.deepEqual([second.kind, second.technology, second.action], ['agent', ['python'], ['review']]);
  // Without a type, each side needs a verb and its own technology and action.
  assert.deepEqual(split('Review the Python parser and deploy the Docker image').map(c => [c.kind, c.evidence]),
    [[null, 'verb'], [null, 'verb']]);
});

test('AC-02 coordinated types share the technology of the sentence only when a clause has none', () => {
  assert.deepEqual(brief('Per il modulo Go servono un subagent per la review e il comando per la build.'),
    [['agent', 'go', false], ['command', 'go', false]]);
  assert.deepEqual(brief('A Kotlin reviewer subagent, and a skill about Docker images'),
    [['agent', 'kotlin', false], ['skill', 'docker', false]]);
  // No verb at the start, inverted order, fronted phrase.
  assert.deepEqual(brief('Per la sicurezza un agente di revisione, per la copertura il comando apposito.'),
    [['agent', '', false], ['command', '', false]]);
  assert.deepEqual(brief('Python review command first, Django reviewer subagent second.'),
    [['command', 'python', false], ['agent', 'django', false]]);
  assert.deepEqual(brief('Have a subagent check the TypeScript changes after running the coverage command'),
    [['agent', 'typescript', false], ['command', 'typescript', false]]);
  assert.deepEqual(brief('Cercami sia l’agente per la build Kotlin sia la skill sulle coroutine'),
    [['agent', 'kotlin', false], ['skill', 'kotlin', false]]);
  // Two commands are still two actions.
  assert.deepEqual(brief('I need a command for the React tests and a command for the React build'),
    [['command', 'react', false], ['command', 'react', false]]);
});

test('AC-03 one action is never divided', () => {
  for (const prompt of [
    'Ask a subagent to review and test the parser',
    'Use a command for the Python and Django tests',
    'Chiedi un subagent oppure un comando per la review Python',
    'Use a skill or a command for the changelog',
    'Carica una skill per i test e spiega l’output del comando',
    'Ask the Go subagent to review the diff and explain what the command does',
    'Mi serve una skill su Kafka e voglio sapere che cosa fa il comando seek',
    'Delega la review al subagent e riassumi il risultato del comando',
    'Compare our agents and commands across projects',
    'Rename the variable called "use the agent and the command" in the fixture',
    'Translate "ask a subagent and run the command" into Italian',
    'Use the command line and the agent loop documentation',
    'Mi serve una skill su Redis e voglio capire che cosa fa il comando EXPIRE',
    'Find a skill about Git and I want to understand what the command rebases',
    'Carica una skill per le query e le migrazioni',
    'Review the parser and test it',
  ]) assert.deepEqual(split(prompt), [], prompt);
});

test('AC-04 a negated clause is marked and quotes stay whole', () => {
  assert.deepEqual(brief('Use the Go test command, do not use a subagent'),
    [['command', 'go', false], ['agent', 'go', true]]);
  assert.deepEqual(brief('Carica la skill Docker e non lanciare il comando di build'),
    [['skill', 'docker', false], ['command', 'docker', true]]);
  assert.deepEqual(texts('Ask a subagent about "a; b and the command" and use the test command'),
    ['Ask a subagent about "a; b and the command"', 'use the test command']);
});

test('the optional Python path keeps its contract', () => {
  const clauses = compoundClauses('Delegate the review to a Rust subagent and find the command for the Rust build');
  assert.deepEqual(clauses.map(c => [c.kind, c.query]), [
    ['agent', 'Delegate the review to a Rust subagent'], ['command', 'find the command for the Rust build']]);
  assert.ok(clauses[0].terms.includes('rust'));
  assert.deepEqual(Object.keys(clauses[0]), ['query', 'kind', 'terms']);
  assert.deepEqual(compoundClauses('Usa un comando; chiedi a un agente la revisione').map(c => c.kind),
    ['command', 'agent']);
  // Still only verb-initial, two different types, no quotes.
  for (const prompt of [
    'For Go I need a subagent and the command',
    'Use the build command and use the test command',
    'Ask a subagent and use the "test" command',
    'Ask a subagent, plus use the test command',
  ]) assert.deepEqual(compoundClauses(prompt), [], prompt);
});

// One agent about the service buries the command of the second action when the sentence is searched whole.
const ROWS = [
  {name: 'agent--kubernetes-reviewer', kind: 'agent', text: 'kubernetes reviewer review manifests ingress'},
  {name: 'agent--ingress-helper', kind: 'agent', text: 'kubernetes ingress manifests staging cluster review'},
  {name: 'ingress-notes', text: 'kubernetes ingress manifests staging cluster review'},
  {name: 'ingress-guide', text: 'kubernetes ingress manifests staging cluster review'},
  {name: 'cmd--docker-build', kind: 'command', text: 'docker build image'},
  {name: 'agent--docker-reviewer', kind: 'agent', text: 'docker reviewer review'},
];
const ASK = 'Ask a subagent to review the kubernetes ingress manifests on the staging cluster '
  + 'and use the command to build the docker image';

function home(t, rows = ROWS, {types = true} = {}) {
  const dir = tempHome(t);
  const file = buildIndex(dir, rows);
  if (types) addTypes(file);
  for (const {name} of rows) writeSkill(dir, name, `BODY ${name}`, `description: about ${name}`);
  return dir;
}

function deliver(dir, prompt, env = {}) {
  let snapshot;
  const out = run({prompt}, 'claude', {FSR_HOME: dir, FSR_CLAUSE_MODE: 'apply', ...env}, value => { snapshot = value; });
  return {text: out?.hookSpecificOutput.additionalContext ?? '', snapshot, ids: snapshot?.shown_candidates ?? []};
}

test('AC-06 each action gets its own resource in the first two places', t => {
  const dir = home(t);
  const off = deliver(dir, ASK, {FSR_CLAUSE_MODE: 'off'});
  assert.ok(!off.ids.includes('cmd--docker-build'));
  assert.equal(off.snapshot.clause_selection, undefined);
  const applied = deliver(dir, ASK);
  assert.deepEqual(applied.ids.slice(0, 2), ['agent--kubernetes-reviewer', 'cmd--docker-build']);
  assert.ok(applied.ids.length <= off.ids.length);
  assert.equal(new Set(applied.ids).size, applied.ids.length);
  assert.deepEqual(applied.snapshot.clause_selection.order, applied.ids);
  assert.deepEqual(applied.snapshot.clause_selection.kinds, ['agent', 'command']);
  // Both actions covered: no alternatives after them, and apply is the default.
  assert.equal(applied.ids.length, 2);
  assert.equal(deliver(dir, ASK, {FSR_CLAUSE_MODE: undefined}).text, applied.text);
});

test('AC-06 the same resource answers only one clause, and a variant of it is not the second', t => {
  const dir = home(t, [
    {name: 'agent--kubernetes-reviewer', kind: 'agent', text: 'kubernetes reviewer review'},
    {name: 'agent--ecc-kubernetes-reviewer', kind: 'agent', text: 'kubernetes reviewer review'},
    {name: 'agent--manifest-checker', kind: 'agent', text: 'kubernetes reviewer review'},
  ]);
  const applied = deliver(dir, 'Ask a subagent to review the kubernetes service and a second subagent to review '
    + 'the kubernetes chart');
  assert.deepEqual(applied.ids.slice(0, 2), ['agent--ecc-kubernetes-reviewer', 'agent--manifest-checker']);
});

test('AC-07 without a candidate for the second clause the rest of the selection stays', t => {
  const rows = ROWS.filter(row => row.name !== 'cmd--docker-build');
  const dir = home(t, rows);
  const off = deliver(dir, ASK, {FSR_CLAUSE_MODE: 'off'});
  const applied = deliver(dir, ASK);
  // The rest is the selection of the whole request.
  assert.deepEqual(applied.ids, ['agent--kubernetes-reviewer',
    ...off.ids.filter(id => id !== 'agent--kubernetes-reviewer')].slice(0, off.ids.length));
  // One action, or an index without the type table: nothing changes.
  const single = 'Ask a subagent to review the kubernetes ingress manifests';
  assert.equal(deliver(dir, single).text, deliver(dir, single, {FSR_CLAUSE_MODE: 'off'}).text);
  const old = home(t, ROWS, {types: false});
  assert.equal(deliver(old, ASK).text, deliver(old, ASK, {FSR_CLAUSE_MODE: 'off'}).text);
});

test('AC-04 AC-08 a negated clause is not searched; shadow only records', t => {
  const dir = home(t);
  const negated = 'Use the command to build the docker image, do not ask a subagent to review kubernetes ingress';
  const applied = deliver(dir, negated);
  assert.ok(applied.ids.includes('cmd--docker-build'));
  assert.ok(!applied.ids.includes('agent--kubernetes-reviewer'));
  const off = deliver(dir, ASK, {FSR_CLAUSE_MODE: 'off'});
  const shadow = deliver(dir, ASK, {FSR_CLAUSE_MODE: 'shadow'});
  assert.equal(shadow.text, off.text);
  assert.deepEqual(shadow.ids, off.ids);
  assert.equal(shadow.snapshot.clause_selection.mode, 'shadow');
  assert.ok(shadow.snapshot.clause_selection.added.includes('cmd--docker-build'));
});

test('AC-09 a resource brought by its clause gets a body only past the ordinary cuts there', t => {
  const faint = {name: 'cmd--docker-build', kind: 'command', text: `docker ${'padding '.repeat(60)}`};
  const dir = home(t, [...ROWS.filter(row => row.name !== faint.name), faint]);
  const applied = deliver(dir, ASK);
  assert.equal(applied.ids[1], 'cmd--docker-build');
  assert.ok(!applied.text.includes('BODY cmd--docker-build'));
  assert.ok(deliver(home(t), ASK).text.includes('BODY cmd--docker-build'));
});

test('AC-02 a capitalised Go inside a request is the language', () => {
  const [, command] = split('Seleziona una skill sulla cache Redis e usa il comando per i test Go del servizio');
  assert.deepEqual(command.technology, ['go']);
  assert.deepEqual(split('Ask a subagent to review the diff and use the command to go over the logs')[1].technology, []);
});

test('AC-06 with equal evidence the title that says more of the clause wins, not the type noun', t => {
  const dir = home(t, [
    {name: 'kotlin-testing', text: 'kotlin coroutine flows testing patterns'},
    {name: 'kotlin-coroutines-flows', text: 'kotlin structured concurrency'},
    {name: 'skill-scout', text: 'kotlin coroutine flows'},
    {name: 'agent--sentinel', kind: 'agent', text: 'kotlin reviewer review'},
  ]);
  const applied = deliver(dir, 'A skill about Kotlin coroutine flows, plus an agent for a review');
  assert.deepEqual(applied.ids, ['kotlin-coroutines-flows', 'agent--sentinel']);
});

// A real type table and descriptions; the search is stubbed, so ranks, scores and ordinary cuts are exact.
// entries: name -> {kind = 'command', text = '', score = -20, passes = true}
function choose(entries, clauses, current = []) {
  const db = new DatabaseSync(':memory:');
  db.exec('CREATE TABLE fsr_resource_types (name TEXT, kind TEXT);'
    + 'CREATE TABLE capability_fts (capability_id TEXT, description TEXT)');
  for (const [name, {kind = 'command', text}] of Object.entries(entries)) {
    db.prepare('INSERT INTO fsr_resource_types VALUES (?,?)').run(name, kind);
    if (text !== undefined) db.prepare('INSERT INTO capability_fts VALUES (?,?)').run(name, text);
  }
  const hit = name => ({id: name, name, score: entries[name].score ?? -20});
  const asked = [];
  const search = (_, query, options) => {
    asked.push([query, options]);
    return Object.keys(entries).filter(name => !options.eligible || options.eligible.includes(name))
      .filter(name => options.anyScore || (entries[name].passes ?? true)).map(hit);
  };
  const plan = select(db, clauses, current, {search, kindOf: name => entries[name].kind ?? 'command',
    add: found => ({staged: found.name, added: true})});
  db.close();
  return plan && {...plan, asked, ids: plan.hits.map(item => item.staged)};
}
const about = (text, extra = {}) => ({text, kind: null, technology: [], action: [], ...extra});
const command = (text, extra = {}) => about(text, {kind: 'command', ...extra});
const first = (entries, clause) => choose(entries, [clause])?.ids[0];

test('AC-06 the words of the title decide between equal evidence, then the score, then the name', () => {
  const rank = (said, a, b) => first({[a]: {score: -20}, [b]: {score: -30}}, command(said));
  // Singular and plural, both ways; a word of one or two letters says nothing.
  assert.equal(rank('the coroutine', 'cmd--coroutines', 'cmd--other'), 'cmd--coroutines');
  assert.equal(rank('the coroutines', 'cmd--coroutine', 'cmd--other'), 'cmd--coroutine');
  assert.equal(rank('the flows', 'cmd--flows', 'cmd--other'), 'cmd--flows');
  assert.equal(rank('the clas', 'cmd--class', 'cmd--other'), 'cmd--class');
  assert.equal(rank('the logs', 'cmd--a_b.logs', 'cmd--other'), 'cmd--a_b.logs');
  assert.equal(rank('go to it', 'cmd--to-it', 'cmd--other'), 'cmd--other');
  // Only a word said, not any word ending like it.
  assert.equal(rank('the flow', 'cmd--flop', 'cmd--other'), 'cmd--other');
  // The type noun is not a title word, nor is the copy suffix of a plugin.
  assert.equal(rank('a command', 'cmd--command-x', 'cmd--other'), 'cmd--other');
  assert.equal(rank('the flows', 'cmd--x--flows', 'cmd--other'), 'cmd--other');
  // Score, then name.
  assert.equal(rank('nothing here', 'cmd--a', 'cmd--b'), 'cmd--b');
  assert.equal(first({'cmd--b': {}, 'cmd--a': {}}, command('nothing here')), 'cmd--a');
});

test('AC-06 eligibility and evidence', () => {
  const clause = command('review the rust crate', {technology: ['rust'], action: ['review']});
  // Evidence beats title words and score; technology beats an action of the same weight.
  assert.equal(first({'cmd--crate': {text: 'rust', score: -90}, 'cmd--review': {text: 'rust'}}, clause),
    'cmd--review');
  assert.equal(first({'cmd--a-review': {score: -90}, 'cmd--rust': {}}, clause), 'cmd--rust');
  // Past the cuts a candidate still needs evidence when the clause names a technology or an action.
  assert.equal(first({'cmd--crate': {text: 'notes'}}, clause), undefined);
  assert.equal(first({'cmd--crate': {text: 'notes'}}, command('the crate', {technology: ['rust']})), undefined);
  assert.equal(first({'cmd--crate': {text: 'notes'}}, command('the crate', {action: ['review']})), undefined);
  // A resource without a row in the text index is read as empty.
  assert.equal(first({'cmd--crate': {}}, command('the crate')), 'cmd--crate');
  // Under the cuts: technology and action, or a title.
  assert.equal(first({'cmd--crate': {text: 'review rust', passes: false}}, clause), 'cmd--crate');
  assert.equal(first({'cmd--crate': {text: 'rust', passes: false}}, clause), undefined);
  // The canonical terms of the clause reach the search; a clause without a type is not restricted.
  const {asked} = choose({'cmd--a': {text: 'review rust'}}, [about('the crate', {technology: ['rust'], action: ['review']})]);
  assert.deepEqual(asked[0], ['the crate', {canonical: ['rust', 'review']}]);
  assert.deepEqual(asked[1], ['the crate', {canonical: ['rust', 'review'], limit: 10, anyScore: true}]);
  // No resource of the type: no search.
  assert.equal(choose({'skill-a': {kind: 'skill'}}, [command('the crate')]), null);
});

test('AC-07 AC-09 the list and its body slots', () => {
  const entries = {'cmd--a': {}, s: {kind: 'skill'}};
  const two = [command('one'), about('two', {kind: 'skill'})];
  const current = [{staged: 'x'}, {staged: 's', bodySlot: 4, matched: 9}, {staged: 'y', bodyEligible: false}];
  const both = choose(entries, two, current);
  assert.deepEqual(both.hits, [{staged: 'cmd--a', added: true, bodySlot: 0}, {staged: 's', added: true, bodySlot: 1}]);
  assert.deepEqual([both.added, both.removed, both.kinds], [['cmd--a'], ['x', 'y'], ['command', 'skill']]);
  // Under the cuts in its clause, a selected hit keeps what it had and a new one gets no body.
  const faint = {'cmd--a': {passes: false, text: 'review rust'}, s: {kind: 'skill', passes: false, text: 'review rust'}};
  const facets = {technology: ['rust'], action: ['review']};
  const kept = choose(faint, [command('one', facets), about('two', {kind: 'skill', ...facets})], current);
  assert.deepEqual(kept.hits, [{staged: 'cmd--a', added: true, bodyEligible: false, bodySlot: 0},
    {staged: 's', bodySlot: 1, matched: 9}]);
  // One action covered: the rest follows after it, within the number of names it had.
  const one = choose({'cmd--a': {}}, two, current);
  assert.deepEqual(one.hits, [{staged: 'cmd--a', added: true, bodySlot: 0}, {staged: 'x', bodySlot: 1},
    {staged: 's', bodySlot: 5, matched: 9}]);
  assert.deepEqual(one.order, ['cmd--a', 'x', 's']);
  assert.deepEqual(one.removed, ['y']);
  assert.deepEqual(choose(entries, two).ids, ['cmd--a', 's']);
});

test('AC-01 AC-04 the first of two good cuts, and a negated part without a type', () => {
  // Without a preference for the opening, the first accepted cut wins.
  assert.equal(compoundClauses('Ask a subagent for tests, then find and use the command')[0].query,
    'Ask a subagent for tests');
  assert.deepEqual(brief('Use the test command, never delegate the review'),
    [['command', '', false], [null, '', true]]);
  assert.deepEqual(brief('Review the Python parser, do not deploy the Docker image'),
    [[null, 'python', false], [null, 'docker', true]]);
});

test('AC-06 AC-07 one term of support is enough, and a slot of zero is kept', () => {
  const crate = command('the crate', {action: ['review']});
  assert.equal(first({'cmd--crate': {text: 'review'}}, crate), 'cmd--crate');
  assert.equal(first({'cmd--flowy': {score: -20}, 'cmd--other': {score: -30}}, command('the flow')), 'cmd--other');
  const rest = choose({'cmd--a': {}}, [command('one'), about('two', {kind: 'skill'})],
    [{staged: 'x'}, {staged: 'z', bodySlot: 0}]);
  assert.deepEqual(rest.hits.map(hit => [hit.staged, hit.bodySlot]), [['cmd--a', 0], ['x', 1]]);
  const tail = choose({'cmd--a': {}}, [command('one'), about('two', {kind: 'skill'})],
    [{staged: 'cmd--a'}, {staged: 'z', bodySlot: 0}]);
  assert.deepEqual(tail.hits.map(hit => [hit.staged, hit.bodySlot]), [['cmd--a', 0], ['z', 1]]);
});

test('AC-05 AC-08 a failed Python route, a stale type row and the folder catalog leave the clauses alone', t => {
  const dir = home(t);
  const expected = deliver(dir, ASK).ids;
  // The optional index exists but the interpreter fails: the lexical route with clauses answers.
  const index = path.join(dir, 'index', 'claude');
  fs.writeFileSync(path.join(index, 'compound.sqlite3'), '');
  const failed = deliver(dir, ASK, {FSR_COMPOUND_PYTHON: process.execPath});
  assert.deepEqual([failed.ids, failed.snapshot.retrieval_route], [expected, 'lexical']);
  // A type row for a resource that sources.json does not know.
  withDb(path.join(index, 'registry.sqlite3'), db =>
    db.exec("INSERT INTO fsr_resource_types VALUES ('cmd--ghost', 'ghost', 'command', 'user')"));
  assert.deepEqual(deliver(dir, ASK).ids, expected);
  // Two actions keep one result each: the catalog does not look at them.
  const catalog = {FSR_DIRECTORY_MODE: 'apply'};
  assert.equal(deliver(dir, ASK, catalog).snapshot.directory_catalog, undefined);
  assert.equal(deliver(dir, ASK, {...catalog, FSR_CLAUSE_MODE: 'off'}).snapshot.directory_catalog.mode, 'apply');
  assert.equal(deliver(dir, ASK, {...catalog, FSR_CLAUSE_MODE: 'shadow'}).snapshot.directory_catalog.mode, 'apply');
});

test('the same job twice, or nothing but refusals, is not divided', () => {
  assert.deepEqual(split('Review the Python parser and review the Docker image'), []);
  assert.deepEqual(split('Do not use a skill and do not run the command'), []);
});
