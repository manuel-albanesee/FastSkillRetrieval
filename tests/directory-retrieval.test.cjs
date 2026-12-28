'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {ASSETS, tempHome, buildIndex, withDb, openIndex, writeSkill, addFacets, addTypes} = require('./support/hook-fixture.cjs');
const {run, search} = require(path.join(ASSETS, 'fsr-hook.cjs'));
const directory = require(path.join(ASSETS, 'fsr-directory.cjs'));

// card: {technology, activity, own, inherited, exclude, kind}
function addCards(file, cards) {
  const sources = JSON.parse(fs.readFileSync(path.join(path.dirname(file), 'sources.json'), 'utf8'));
  withDb(file, db => {
    db.exec('CREATE TABLE fsr_directory_facets (card_id TEXT NOT NULL, name TEXT NOT NULL, path TEXT NOT NULL,'
      + ' dimension TEXT NOT NULL, concept TEXT NOT NULL, provenance TEXT NOT NULL, revision TEXT NOT NULL,'
      + ' PRIMARY KEY (card_id, dimension, concept, provenance)) WITHOUT ROWID');
    const insert = db.prepare('INSERT OR IGNORE INTO fsr_directory_facets VALUES (?,?,?,?,?,?,?)');
    for (const [name, card] of Object.entries(cards)) {
      const add = (dimension, concept, provenance = 'own') => insert.run(
        `card.${name}`, name, 'p', dimension, concept, provenance, 'r');
      if (card.technology) add('technology', card.technology, 'inherited');
      add('kind', card.kind ?? sources[name].kind);
      if (card.activity) add('activity', card.activity, 'inherited');
      for (const term of card.own ?? []) add('alias', term);
      for (const term of card.inherited ?? []) add('alias', term, 'inherited');
      for (const term of card.exclude ?? []) add('exclude', term);
    }
  });
}

// Scores follow the number of request words in the text: `rows` come out in the order written.
function setup(t, rows, cards, {types} = {}) {
  const home = tempHome(t);
  const file = buildIndex(home, rows);
  if (types) addTypes(file);
  if (cards) addCards(file, cards);
  return {home, file};
}

function deliver(home, prompt, env = {}) {
  let snapshot;
  const out = run({prompt}, 'claude', {FSR_HOME: home, FSR_INTENT_MODE: 'off', ...env},
    value => { snapshot = value; });
  return {out, snapshot, order: snapshot?.candidates.map(hit => hit.id)};
}

const APPLY = {FSR_DIRECTORY_MODE: 'apply'};
const EXTEND = {...APPLY, FSR_DIRECTORY_EXTEND: '1'};
const PROMPT = 'review golang websocket handler leaking connections';
const TEXT = 'review golang websocket handler leaking connections';
const WEAKER = 'review golang websocket handler leaking';
const ROWS = [{name: 'socket-notes', text: TEXT}, {name: 'gopher-review', text: WEAKER}];
const CARDS = {'gopher-review': {technology: 'go', activity: 'review'}};

test('AC-01 off and shadow deliver the same bytes; shadow records the difference only', t => {
  const {home} = setup(t, ROWS, CARDS);
  const off = deliver(home, PROMPT);
  assert.deepEqual(off.order, ['socket-notes', 'gopher-review']);
  assert.equal(off.snapshot.directory_catalog, undefined);
  for (const env of [{FSR_DIRECTORY_MODE: 'off'}, {FSR_DIRECTORY_MODE: 'nonsense'}]) {
    assert.deepEqual(deliver(home, PROMPT, env).out, off.out);
  }
  const shadow = deliver(home, PROMPT, {FSR_DIRECTORY_MODE: 'shadow'});
  assert.deepEqual(shadow.out, off.out);
  assert.deepEqual(shadow.order, off.order);
  const {ms, ...record} = shadow.snapshot.directory_catalog;
  assert.ok(ms >= 0 && ms < 5000);
  assert.deepEqual(record, {mode: 'shadow', version: directory.VERSION, reason: 'changed',
    order: ['gopher-review', 'socket-notes'], added: [], removed: [],
    evidence: [{id: 'gopher-review', card: 'card.gopher-review', technology: true, action: true}]});
  const applied = deliver(home, PROMPT, APPLY);
  assert.deepEqual(applied.order, ['gopher-review', 'socket-notes']);
  assert.equal(applied.snapshot.directory_catalog.mode, 'apply');
  // Codex is unchanged: the catalog is never consulted for it.
  const codex = env => run({prompt: PROMPT}, 'codex', {FSR_HOME: home, ...env});
  assert.deepEqual(codex(APPLY), codex({}));
});

test('AC-05 a missing or contradictory table keeps the previous selection and says why', t => {
  const plain = setup(t, ROWS);
  const missing = deliver(plain.home, PROMPT, APPLY);
  assert.deepEqual(missing.out, deliver(plain.home, PROMPT).out);
  assert.equal(missing.snapshot.directory_catalog.reason, 'no_table');
  // The kind of the card disagrees with the installed resource (a removed or replaced plugin).
  const stale = setup(t, ROWS, {'gopher-review': {technology: 'go', activity: 'review', kind: 'agent'}});
  const incoherent = deliver(stale.home, PROMPT, APPLY);
  assert.equal(incoherent.snapshot.directory_catalog.reason, 'incoherent_table');
  assert.deepEqual(incoherent.order, ['socket-notes', 'gopher-review']);
  const two = setup(t, ROWS, CARDS);
  withDb(two.file, db => db.prepare(
    "INSERT INTO fsr_directory_facets VALUES ('other','gopher-review','p','technology','python','own','r')").run());
  assert.equal(deliver(two.home, PROMPT, APPLY).snapshot.directory_catalog.reason, 'incoherent_table');
  const broken = setup(t, ROWS);
  withDb(broken.file, db => db.exec('CREATE TABLE fsr_directory_facets (name TEXT)'));
  const error = deliver(broken.home, PROMPT, APPLY);
  assert.equal(error.snapshot.directory_catalog.reason, 'error');
  assert.deepEqual(error.order, ['socket-notes', 'gopher-review']);
});

test('AC-05 signals: go as a verb, quoted text, negation and chatter activate nothing', () => {
  const technologies = prompt => directory.signals(prompt)?.technologies ?? null;
  assert.deepEqual(technologies('lets go through the onboarding checklist'), []);
  assert.deepEqual(technologies('rename the label "golang worker" in the sidebar'), []);
  assert.deepEqual(technologies('run go vet on the billing worker'), ['go']);
  assert.equal(directory.signals('tidy the worker without touching golang'), null);
  assert.equal(directory.signals('translate the word "golang"'), null);
  const request = directory.signals('ask a python agent to review the ledger');
  assert.equal(request.kind, 'agent');
  assert.deepEqual(request.activities, ['review']);
});

test('AC-05 reorder: technology first, then action; other technology, excludes and verbs do not count', t => {
  const rows = [
    {name: 'plain', text: TEXT},
    {name: 'go-ideas', text: WEAKER},
    {name: 'py-review', text: WEAKER},
    {name: 'go-inspect', text: 'review golang websocket handler'},
  ];
  const {home} = setup(t, rows, {
    'go-ideas': {technology: 'go'},
    'go-inspect': {technology: 'go', activity: 'review'},
    'py-review': {technology: 'python', activity: 'review', own: ['websocket handler']},
  });
  assert.deepEqual(deliver(home, PROMPT).order, ['plain', 'go-ideas', 'py-review']);
  // Only retrieved candidates are reordered: go-inspect stays out, py-review names another technology.
  assert.deepEqual(deliver(home, PROMPT, APPLY).order, ['go-ideas', 'plain', 'py-review']);

  const excluded = setup(t, ROWS, {'gopher-review': {technology: 'go', activity: 'review', exclude: ['websocket']}});
  assert.deepEqual(deliver(excluded.home, PROMPT, APPLY).order, ['socket-notes', 'gopher-review']);
  // Action alone is not evidence.
  const action = setup(t, [{name: 'a', text: 'review the websocket handler today'}, {name: 'b', text: 'review the websocket handler'}],
    {b: {technology: 'go', activity: 'review'}});
  assert.deepEqual(deliver(action.home, 'review the websocket handler today', APPLY).order, ['a', 'b']);
});

test('AC-05 aliases are whole word sequences; an alias with go needs the language', t => {
  const rows = [{name: 'a', text: 'deadline propagation checklist go test'},
    {name: 'b', text: 'deadline propagation checklist go'}];
  const {home} = setup(t, rows, {b: {technology: 'go', activity: 'test', own: ['go test', 'deadline propagation']}});
  assert.deepEqual(deliver(home, 'write the deadline propagation checklist', APPLY).order, ['b', 'a']);
  const verb = setup(t, rows, {b: {technology: 'go', activity: 'test', own: ['go test']}});
  assert.deepEqual(deliver(verb.home, 'lets go test the deadline checklist', APPLY).order, ['a', 'b']);
});

test('AC-05 two technologies keep their order when the evidence is equal', t => {
  const rows = [{name: 'py', text: 'compare golang python schedulers'}, {name: 'go', text: 'compare golang python'}];
  const {home} = setup(t, rows, {py: {technology: 'python'}, go: {technology: 'go'}});
  const result = deliver(home, 'compare golang and python schedulers', APPLY);
  assert.deepEqual(result.order, ['py', 'go']);
  assert.equal(result.snapshot.directory_catalog.reason, 'unchanged');
});

test('a result moved up by the catalog gets no body; the others keep their body slot', t => {
  const {home} = setup(t, ROWS, CARDS);
  writeSkill(home, 'socket-notes', 'NOTES BODY');
  writeSkill(home, 'gopher-review', 'REVIEW BODY');
  const env = {...APPLY, FSR_BODY_HITS: '1'};
  const before = deliver(home, PROMPT, {FSR_BODY_HITS: '1'}).out.hookSpecificOutput.additionalContext;
  assert.match(before, /NOTES BODY/);
  const after = deliver(home, PROMPT, env).out.hookSpecificOutput.additionalContext;
  assert.doesNotMatch(after, /REVIEW BODY/);
  assert.match(after, /NOTES BODY/);
});

test('a supported result of the requested type keeps the first place', t => {
  const rows = [
    {name: 'agent--a-socket', kind: 'agent', text: TEXT},
    {name: 'agent--gopher', kind: 'agent', text: WEAKER},
  ];
  const cards = {'agent--gopher': {technology: 'go', activity: 'review'}};
  const {home} = setup(t, rows, cards, {types: true});
  const prompt = 'ask a golang agent to review the websocket handler leaking connections';
  assert.deepEqual(deliver(home, prompt, APPLY).order, ['agent--a-socket', 'agent--gopher']);
  // Without a requested type the card moves ahead.
  assert.deepEqual(deliver(home, PROMPT, APPLY).order, ['agent--gopher', 'agent--a-socket']);
});

test('laboratory extension adds branch resources within the name budget, without bodies', t => {
  const rows = [
    ...['a1', 'a2', 'a3'].map(name => ({name, text: TEXT})),
    {name: 'agent--x', kind: 'agent', text: TEXT}, {name: 'agent--y', kind: 'agent', text: TEXT},
    {name: 'gopher-review', text: WEAKER}, {name: 'py-review', text: WEAKER},
  ];
  const {home, file} = setup(t, rows,
    {'gopher-review': {technology: 'go', activity: 'review'}, 'py-review': {technology: 'python', activity: 'review'}});
  writeSkill(home, 'gopher-review', 'REVIEW BODY');
  withDb(file, db => assert.equal(search(db, PROMPT).some(hit => hit.name === 'gopher-review'), false));
  assert.equal(deliver(home, PROMPT, APPLY).order.includes('gopher-review'), false);
  const extended = deliver(home, PROMPT, EXTEND);
  assert.equal(extended.order.length, 5);
  assert.equal(extended.order[0], 'gopher-review');
  assert.equal(extended.order.includes('py-review'), false);
  const record = extended.snapshot.directory_catalog;
  assert.deepEqual(record.added, ['gopher-review']);
  assert.equal(record.removed.length, 1);
  assert.doesNotMatch(extended.out.hookSpecificOutput.additionalContext, /REVIEW BODY/);
  // Technology without an action or an alias is not a reliable signal.
  assert.equal(deliver(home, 'golang websocket handler leaking connections', EXTEND).order.includes('gopher-review'), false);
});

test('AC-05 the branch finds nothing when the installed resource is gone', t => {
  const {home} = setup(t, [{name: 'other', text: TEXT}, {name: 'gopher-review', status: 'disabled', text: WEAKER}], CARDS);
  assert.deepEqual(deliver(home, PROMPT, EXTEND).order, ['other']);
});

// `select` alone, with stand-in hits: `found` is what the search returns for the branch of the request.
function selection(t, names, cards, {found = [], maxHits = 5, strong = () => false, prompt = PROMPT, texts = {}} = {}) {
  const rows = [...new Set([...names, ...found])].map(name => ({name, text: texts[name] ?? 'nothing here',
    kind: name.startsWith('agent--') ? 'agent' : 'skill'}));
  const installed = new Set(rows.map(row => row.name));
  const {home, file} = setup(t, rows, Object.fromEntries(Object.entries(cards).filter(([name]) => installed.has(name))));
  const sources = JSON.parse(fs.readFileSync(path.join(home, 'index', 'claude', 'sources.json'), 'utf8'));
  const db = openIndex(t, file);
  const asked = [];
  const run = (hits, extend = found.length > 0) => directory.select(db, prompt, hits, {
    sources, strong, extend, maxHits, add: hit => ({staged: hit.name, kind: 'skill'}),
    search: (_db, _query, options) => { asked.push(options); return found.map(name => ({name})); },
  });
  return {run, asked, hits: names.map(name => ({staged: name, kind: name.startsWith('agent--') ? 'agent' : 'skill'}))};
}

const GO = {technology: 'go', activity: 'review'};

test('budget: the weak result without evidence leaves first, never the first one', t => {
  const cards = {g: GO};
  const options = {found: ['g'], maxHits: 3, strong: hit => hit.staged === 'c'};
  const {run, hits, asked} = selection(t, ['a', 'b', 'c'], cards, options);
  const result = run(hits);
  assert.deepEqual(result.order, ['g', 'a', 'c']);
  assert.deepEqual([result.added, result.removed], [['g'], ['b']]);
  assert.deepEqual(asked, [{eligible: ['g'], limit: 5, canonical: ['go', 'review']}]);
  assert.equal(result.hits[0].bodyEligible, false);
  // Every other result is strong: the last of them leaves.
  const strong = selection(t, ['a', 'b', 'c'], cards, {...options, strong: () => true});
  assert.deepEqual(strong.run(strong.hits).order, ['g', 'a', 'b']);
  // Only the first result has no evidence: the addition is the one that does not fit.
  const full = selection(t, ['a', 'b'], {b: GO, g: GO}, {found: ['g'], maxHits: 2});
  assert.deepEqual(full.run(full.hits).order, ['b', 'a']);
  // A selection already larger than the budget is not cut.
  const large = selection(t, ['a', 'b', 'c'], cards, {maxHits: 1});
  assert.deepEqual(large.run(large.hits).order, ['a', 'b', 'c']);
  // The branch may return more than five resources: five at most are used.
  const many = ['g', 'h', 'i', 'j', 'k', 'l'];
  const wide = selection(t, [], Object.fromEntries(many.map(name => [name, GO])), {found: many, maxHits: 9});
  assert.deepEqual(wide.run([]).order, many.slice(0, 5));
});

test('body slots: an earlier slot is kept and only a result that moves up loses its body', t => {
  const {run, hits} = selection(t, ['a', 'b', 'g'], {g: GO});
  const result = run([{...hits[0], bodySlot: 1}, {...hits[1], bodySlot: 0}, hits[2]]);
  assert.deepEqual(result.hits.map(hit => [hit.staged, hit.bodySlot, hit.bodyEligible]),
    [['g', 2, false], ['a', 1, undefined], ['b', 0, undefined]]);
  assert.equal(result.reason, 'changed');
  const same = selection(t, ['g', 'a'], {g: GO});
  const kept = same.run(same.hits);
  assert.equal(kept.reason, 'unchanged');
  assert.equal(kept.hits, same.hits);
  assert.deepEqual(selection(t, [], {}).run([]).order, []);
});

test('the requested type ranks above technology, and an unsupported typed first result is not pinned', t => {
  const prompt = 'ask a golang agent to review the websocket handler';
  const cards = {'skill-go': GO, 'agent--plain': {technology: 'go'}};
  const {run, hits} = selection(t, ['agent--other', 'skill-go', 'agent--plain'], cards, {prompt});
  assert.deepEqual(run(hits).order, ['agent--plain', 'skill-go', 'agent--other']);
  const pinned = selection(t, ['agent--other', 'agent--plain'], cards,
    {prompt, texts: {'agent--other': 'golang services'}});
  assert.deepEqual(pinned.run(pinned.hits).order, ['agent--other', 'agent--plain']);
});

test('evidence: own aliases carry the action, folder aliases only the technology; unmoved results keep bodies', t => {
  const cards = {
    a: {technology: 'go'},
    b: {technology: 'go', inherited: ['websocket handler']},
    c: {technology: 'go', own: ['websocket handler']},
  };
  const {run, hits} = selection(t, ['a', 'b', 'c'], cards, {prompt: 'trace the websocket handler'});
  assert.deepEqual(run(hits).order, ['c', 'b', 'a']);
  const action = selection(t, ['first', 'other', 'tech', 'both'],
    {first: GO, tech: {technology: 'go'}, both: GO});
  const result = action.run(action.hits);
  assert.deepEqual(result.order, ['first', 'both', 'tech', 'other']);
  assert.equal(result.hits[0].bodyEligible, undefined);
});

test('only a result of the requested type is pinned, and a card without a source is incoherent', t => {
  const prompt = 'ask a golang agent to review the websocket handler';
  const {run, hits} = selection(t, ['helper', 'agent--plain'], {'agent--plain': {technology: 'go'}},
    {prompt, texts: {helper: 'golang services'}});
  assert.deepEqual(run(hits).order, ['agent--plain', 'helper']);
  assert.deepEqual(run([]).order, []);
  const gone = setup(t, ROWS, CARDS);
  const sources = path.join(gone.home, 'index', 'claude', 'sources.json');
  fs.writeFileSync(sources, JSON.stringify({'socket-notes': {kind: 'skill', name: 'socket-notes'}}));
  assert.equal(deliver(gone.home, PROMPT, APPLY).snapshot.directory_catalog.reason, 'incoherent_table');
});

test('the name budget leaves room for branch resources next to a short selection', t => {
  const strongest = 'review golang websocket handler leaking connections production gateway timeout';
  const weak = `review golang ${'appendix notes glossary '.repeat(3)}`;
  const {home} = setup(t, [{name: 'only', text: strongest}, {name: 'gopher-review', text: weak}], CARDS);
  assert.deepEqual(deliver(home, strongest, APPLY).order, ['only']);
  assert.deepEqual(deliver(home, strongest, EXTEND).order, ['gopher-review', 'only']);
});

test('one recognised action is reordered, two are left as the taxonomy ordered them', t => {
  const tagged = (file, names) => addFacets(file, names.flatMap(([name, technology]) => [
    ['technology', technology, name, 'skill', 'name'], ['activity', 'review', name, 'skill', 'name']]));
  const one = setup(t, ROWS, CARDS);
  tagged(one.file, [['socket-notes', 'go'], ['gopher-review', 'go']]);
  const single = deliver(one.home, PROMPT, APPLY);
  assert.equal(single.snapshot.coding_taxonomy.status, 'applied');
  assert.deepEqual(single.order, ['gopher-review', 'socket-notes']);
  const both = 'review golang websocket handler and review python billing worker';
  const rows = [{name: 'go-notes', text: 'review golang websocket handler'},
    {name: 'py-notes', text: 'review python billing worker'}];
  const two = setup(t, rows, {'py-notes': {technology: 'python', activity: 'review'}});
  tagged(two.file, [['go-notes', 'go'], ['py-notes', 'python']]);
  const clauses = deliver(two.home, both, APPLY);
  assert.equal(clauses.snapshot.coding_taxonomy.clauses.length, 2);
  assert.equal(clauses.snapshot.directory_catalog, undefined);
  assert.deepEqual(clauses.order, ['go-notes', 'py-notes']);
});

test('a card that states two technologies is incoherent, and a negated request gives no signal', t => {
  const {home, file} = setup(t, ROWS, CARDS);
  assert.equal(deliver(home, `do not ${PROMPT}`, APPLY).snapshot.directory_catalog.reason, 'no_signal');
  withDb(file, db => db.prepare('INSERT INTO fsr_directory_facets VALUES (?,?,?,?,?,?,?)')
    .run('card.gopher-review', 'gopher-review', 'p', 'technology', 'rust', 'own', 'r'));
  assert.equal(deliver(home, PROMPT, APPLY).snapshot.directory_catalog.reason, 'incoherent_table');
});
