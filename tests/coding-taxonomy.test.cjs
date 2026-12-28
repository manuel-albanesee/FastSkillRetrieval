'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const {DatabaseSync} = require('node:sqlite');
const {ASSETS, tempHome, buildIndex, openIndex, addFacets} = require('./support/hook-fixture.cjs');
const {search} = require(path.join(ASSETS, 'fsr-hook.cjs'));
const {retrieve, compoundScopes, partialFallback, requestedType, requestTechnologies, selectType} = require(path.join(ASSETS, 'fsr-coding-taxonomy.cjs'));

const FACETS = [
  ['technology', 'go', 'go-review', 'skill', 'name'],
  ['activity', 'review', 'go-review', 'skill', 'name'],
];
const fallbackOptions = {isStrong: () => true, limit: 3, agentSlots: 2, bodyLimit: 2};

function indexWith(t, digest, facets = true) {
  const file = buildIndex(tempHome(t), [{name: 'go-review', text: 'review golang go service code'}]);
  if (facets) addFacets(file, FACETS, digest);
  return openIndex(t, file);
}

test('AC-05 go verb and stale vocabulary', t => {
  const db = indexWith(t);
  // "golang" opens the Go scope.
  const applied = retrieve(db, 'review the golang service code', search, 5);
  assert.equal(applied.status, 'applied');
  assert.deepEqual(applied.clauses, [{technology: ['go'], activity: 'review', kind: null, eligible: 1}]);
  assert.deepEqual(applied.hits.map(h => h.name), ['go-review']);
  // The English verb "go" does not.
  const verb = 'go and review the service code';
  assert.deepEqual(retrieve(db, verb, search, 5), {status: 'fallback', reason: 'ambiguous_or_unscoped'});
  assert.equal(partialFallback(db, 'go over the service code', [], search, fallbackOptions), null);
  assert.equal(partialFallback(db, 'golang service code', [], search, fallbackOptions).technology, 'go');

  // An index built from another vocabulary is not scoped.
  const stale = indexWith(t, '0'.repeat(64));
  assert.deepEqual(retrieve(stale, 'review the golang service code', search, 5),
    {status: 'fallback', reason: 'stale_vocabulary'});
  assert.deepEqual(compoundScopes(stale, 'review the golang service code',
    [{query: 'review the golang service code', kind: 'skill'}]),
  {status: 'fallback', reason: 'stale_vocabulary'});
  assert.equal(partialFallback(stale, 'golang service code', [], search, fallbackOptions), null);
  // An empty vocabulary table is stale too.
  const file = buildIndex(tempHome(t), [{name: 'go-review', text: 'review golang go service code'}]);
  addFacets(file, FACETS);
  const writer = new DatabaseSync(file);
  writer.exec('DELETE FROM fsr_coding_vocabulary');
  writer.close();
  const empty = openIndex(t, file);
  assert.deepEqual(retrieve(empty, 'review the golang service code', search, 5),
    {status: 'fallback', reason: 'stale_vocabulary'});
  assert.equal(partialFallback(empty, 'golang service code', [], search, fallbackOptions), null);

  // Nor is an index without the facet tables.
  assert.deepEqual(retrieve(indexWith(t, undefined, false), 'review the golang service code', search, 5),
    {status: 'fallback', reason: 'facets_unavailable'});
});

test('AC-01 the requested type is the object of a request', () => {
  const cases = {
    agent: [
      'Ask the Python subagent to inspect the retry loop',
      'Delegate the schema migration to a subagent',
      'Affida il controllo delle dipendenze a un agente',
      'Which agent handles flaky browser tests?',
      'Have the security agent look at this handler',
      'Chiedi al subagent Swift di controllare la concorrenza e di spiegare l’output del comando xcodebuild',
    ],
    skill: [
      'I need a skill for Terraform state files',
      'Cerco una skill per le query lente',
      'Find me a good skill about pagination',
      'Mi serve una skill su Kafka e voglio sapere che cosa fa il comando seek',
    ],
    command: [
      'Use the installed command to refresh the docs',
      'Quale comando lancio per la copertura dei test?',
      'Qual è il comando per preparare una release?',
      'Suggerisci un comando per ripulire i branch',
    ],
  };
  for (const [kind, prompts] of Object.entries(cases)) {
    for (const prompt of prompts) assert.equal(requestedType(prompt), kind, prompt);
  }
});

test('AC-02 a type only mentioned, quoted, negated or contested changes nothing', () => {
  for (const prompt of [
    'Explain what the command output means',
    'Summarize how to use the command in the README',
    'Labels for the board: agent, skill, command',
    'Metti tra virgolette il titolo del comando Docker',
    'La mia responsabile ha citato una skill GraphQL',
    'Rename the variable called "use the agent" in the fixture',
    'Non usare il comando, leggi solo il file',
    'Do not use the agent for this typo',
    'Compare our agents and commands across projects',
    'I need agents and skills documented',
    'Use the command line to list the files',
    'A cosa serve il comando rebase?',
    'I have a command that keeps failing',
    'Use a skill or a command for the changelog',
    'I need a skill and a command for the changelog',
    'Chiedi a un agente la review e usa il comando di build',
    'traduci la frase "usa il comando"',
    'translate the following sentence: use the command',
  ]) assert.equal(requestedType(prompt), null, prompt);
});

test('go is a technology only with context', () => {
  for (const prompt of [
    'a goroutine never returns', 'go vet complains about the struct', 'the go.mod file is stale',
    'split the Go module in two', 'ask the Go subagent', 'the compiler fails in our Go code',
    'why is the Go build slow', 'dividi in due il modulo Go', 'GOLANG generics are verbose',
  ]) assert.ok(requestTechnologies(prompt).includes('go'), prompt);
  for (const prompt of [
    'go ahead and refactor the parser', 'go through the list of commands', 'Go build me a landing page',
    'let the agent go through the logs', 'then we go test the idea with users', 'make the code go faster',
  ]) assert.deepEqual(requestTechnologies(prompt), [], prompt);
});

const ASK = 'use the command to review the kubernetes service';

// A real type table and descriptions; the restricted search is stubbed, so ranks and scores are exact.
// entries: name -> {kind = 'command', text = '', score = -20}
function select(entries, current, scoped, prompt = ASK) {
  const db = new DatabaseSync(':memory:');
  db.exec('CREATE TABLE fsr_resource_types (name TEXT, kind TEXT);'
    + 'CREATE TABLE capability_fts (capability_id TEXT, description TEXT)');
  const hit = name => ({id: name, name, score: entries[name].score ?? -20});
  for (const [name, {kind = 'command', text = ''}] of Object.entries(entries)) {
    db.prepare('INSERT INTO fsr_resource_types VALUES (?,?)').run(name, kind);
    db.prepare('INSERT INTO capability_fts VALUES (?,?)').run(name, text);
  }
  const plan = selectType(db, prompt, current.map(hit), () => scoped.map(hit),
    name => entries[name].kind ?? 'command');
  db.close();
  return plan && plan.hits.map(item => item.name);
}
const other = {kind: 'skill'};

test('typed selection: evidence, then score, then name', () => {
  const rank = (a, b) => select({s: other, ...a, ...b}, ['s'], [...Object.keys(a), ...Object.keys(b)])?.[0];
  // The description counts, from its first word, when the title says nothing.
  assert.equal(rank({'cmd--notes': {text: 'review of pull requests'}}, {}), 'cmd--notes');
  assert.equal(rank({'cmd--notes': {text: 'kubernetes notes'}}, {}), 'cmd--notes');
  // Nothing past the first 400 characters or after a scope exclusion.
  assert.equal(rank({'cmd--notes': {text: `${'x '.repeat(200)}review`}}, {}), undefined);
  assert.equal(rank({'cmd--notes': {text: 'notes, not for review'}}, {}), undefined);
  // A title about another technology is not supported, whatever its action.
  assert.equal(rank({'cmd--helm-review': {text: 'review kubernetes'}}, {}), undefined);
  // Technology wins over an action of the same weight; the title over the description.
  assert.equal(rank({'cmd--a-review': {score: -90}}, {'cmd--kubernetes': {}}), 'cmd--kubernetes');
  assert.equal(rank({'cmd--a': {text: 'review', score: -90}}, {'cmd--b-review': {}}), 'cmd--b-review');
  assert.equal(rank({'cmd--kubernetes': {}}, {'cmd--a-review': {score: -90}}), 'cmd--kubernetes');
  assert.equal(rank({'cmd--kubernetes-a': {score: -20}}, {'cmd--kubernetes-b': {score: -30}}), 'cmd--kubernetes-b');
  // A first hit about another technology does not count as covering the requested one.
  assert.equal(select({'helm-notes': other, 'cmd--a-review': {}}, ['helm-notes'], ['cmd--a-review'])[0],
    'cmd--a-review');
  // Same evidence: the better BM25, then the name.
  assert.equal(rank({'cmd--a-review': {score: -20}}, {'cmd--b-review': {score: -30}}), 'cmd--b-review');
  assert.equal(rank({'cmd--b-review': {score: -30}}, {'cmd--a-review': {score: -20}}), 'cmd--b-review');
  assert.equal(rank({'cmd--b-review': {}}, {'cmd--a-review': {}}), 'cmd--a-review');
});

test('typed selection: what it replaces and when it leaves the list alone', () => {
  const entries = {a: other, b: other, 'cmd--x': {}, 'cmd--y': {}, 'cmd--review': {}};
  const run = current => select(entries, current, ['cmd--review']);
  // The lowest ranked hit of another type goes, wherever it is.
  assert.deepEqual(run(['cmd--x', 'a', 'b', 'cmd--y']), ['cmd--review', 'cmd--x', 'a', 'cmd--y']);
  assert.deepEqual(run(['a', 'cmd--x', 'cmd--y']), ['cmd--review', 'cmd--x', 'cmd--y']);
  // All of the requested type: the last one goes.
  assert.deepEqual(run(['cmd--x', 'cmd--y']), ['cmd--review', 'cmd--x']);
  // Already listed: it only moves up. Already first, or nothing to replace: no change.
  assert.deepEqual(run(['a', 'cmd--review', 'b']), ['cmd--review', 'a', 'b']);
  assert.equal(run(['cmd--review', 'a']), null);
  assert.deepEqual(run([]), ['cmd--review']);
  assert.equal(select(entries, ['a'], []), null);
  assert.equal(select({a: other}, ['a'], []), null);
  assert.equal(select(entries, ['a'], ['cmd--review'], 'review the kubernetes service'), null);
});

// The candidate exists only when the score cuts are dropped.
function admitted(name, text, current = [], prompt = 'use the command to review the kubernetes service') {
  const db = new DatabaseSync(':memory:');
  db.exec('CREATE TABLE fsr_resource_types (name TEXT, kind TEXT);'
    + 'CREATE TABLE capability_fts (capability_id TEXT, description TEXT)');
  db.prepare("INSERT INTO fsr_resource_types VALUES (?,'command')").run(name);
  db.prepare('INSERT INTO capability_fts VALUES (?,?)').run(name, text);
  const hit = id => ({id, name: id, score: -3});
  const search = (_, __, opts) => (opts.anyScore && opts.eligible.includes(name) ? [hit(name)] : []);
  const plan = selectType(db, prompt, current.map(hit), search,
    id => (id === name ? 'command' : 'skill'));
  db.close();
  return plan && plan.hits.map(item => item.name);
}

test('AC-06 AC-07 under the score cuts only technology with action, or a title, admits', () => {
  assert.deepEqual(admitted('cmd--notes', 'review of kubernetes manifests'), ['cmd--notes']);
  assert.equal(admitted('cmd--notes', 'review of pull requests'), null);
  assert.equal(admitted('cmd--notes', 'kubernetes pointers'), null);
  assert.deepEqual(admitted('cmd--kubernetes', 'pointers'), ['cmd--kubernetes']);
  assert.deepEqual(admitted('cmd--review', 'pointers'), ['cmd--review']);
  // A title about another technology stays out, and so does a request that names no type.
  assert.equal(admitted('cmd--helm-review', 'review kubernetes'), null);
  assert.equal(admitted('cmd--review', 'kubernetes', [], 'review the kubernetes service'), null);
  // With a selection it takes one place, not an extra one.
  assert.deepEqual(admitted('cmd--review', 'pointers', ['a', 'b']), ['cmd--review', 'a']);
});

