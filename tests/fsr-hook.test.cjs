'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {ASSETS, PROMPT, tempHome, buildIndex, withDb, openIndex, writeSkill, addFacets, addTypes} = require('./support/hook-fixture.cjs');
const {search, strong, run, renderHits, diagnose} = require(path.join(ASSETS, 'fsr-hook.cjs'));

// Stand-in connection with exact bm25 scores, to probe the cuts on their boundaries.
// rows are given already ordered, as SQL would return them.
function scored(rows) {
  return {
    prepare: sql => ({
      all: (...args) => rows
        .filter(([name]) => !sql.includes("'agent--%'") || name.startsWith('agent--'))
        .slice(0, args.at(-1))
        .map(([name, score]) => ({id: name, name, kind: 'skill', score})),
      get: () => undefined,
    }),
  };
}
const names = hits => hits.map(h => h.name);
const cut = rows => names(search(scored(rows), 'alpha beta'));

test('AC-01 search thresholds, limits and agent slots', t => {
  // Absolute threshold -12: equal is admitted, just above is not.
  assert.deepEqual(cut([['a', -13], ['b', -12], ['c', -11.999]]), ['a', 'b']);
  assert.deepEqual(cut([['a', -11.999]]), []);
  // Relative cut at 0.6 of the best score.
  assert.deepEqual(cut([['a', -40], ['b', -24], ['c', -23.999]]), ['a', 'b']);
  // Three shared positions.
  assert.deepEqual(cut([['a', -30], ['b', -29], ['c', -28], ['d', -27]]), ['a', 'b', 'c']);
  // Reserved agent slots: two at most, ranked and cut among agents only.
  const top = [['a', -90], ['b', -89], ['c', -88]];
  assert.deepEqual(cut([...top, ['agent--x', -20], ['agent--y', -19], ['agent--z', -18]]),
    ['a', 'b', 'c', 'agent--x', 'agent--y']);
  // An agent already in the top three takes one of the two agent slots.
  assert.deepEqual(cut([['a', -90], ['agent--w', -89], ['c', -88], ['agent--x', -60], ['agent--y', -59]]),
    ['a', 'agent--w', 'c', 'agent--x']);
  assert.deepEqual(cut([['agent--u', -90], ['agent--v', -89], ['c', -88], ['agent--x', -60]]),
    ['agent--u', 'agent--v', 'c']);
  // The agent cuts still apply: below threshold, or below 0.6 of the best agent.
  assert.deepEqual(cut([...top, ['agent--x', -11.999]]), ['a', 'b', 'c']);
  assert.deepEqual(cut([...top, ['agent--x', -30], ['agent--y', -17.999]]), ['a', 'b', 'c', 'agent--x']);
  // Fewer than two request terms: no search at all.
  assert.deepEqual(search(scored([['a', -90]]), 'alpha'), []);

  // Real SQL: equal scores are ordered by name, disabled rows are excluded, agents are recovered.
  const home = tempHome(t);
  const file = buildIndex(home, [
    {name: 'aac'}, {name: 'aab'}, {name: 'aaa'}, {name: 'aad'},
    {name: 'aa0', status: 'disabled'},
    {name: 'agent--z', kind: 'agent'}, {name: 'agent--x', kind: 'agent'}, {name: 'agent--y', kind: 'agent'},
  ]);
  const db = openIndex(t, file);
  const hits = search(db, PROMPT);
  assert.deepEqual(names(hits), ['aaa', 'aab', 'aac', 'agent--x', 'agent--y']);
  assert.equal(new Set(hits.map(h => h.score)).size, 1);
  assert.ok(hits[0].score <= -12);
  // eligible restricts the candidates, including the agent query.
  assert.deepEqual(names(search(db, PROMPT, {eligible: ['aad', 'aa0', 'agent--z']})), ['aad', 'agent--z']);
  assert.deepEqual(search(db, PROMPT, {eligible: ['aa0']}), []);

  // Coverage counts the request's own words; a translated-only word weighs 0.7.
  const other = tempHome(t);
  const translated = openIndex(t, buildIndex(other, [{name: 'sec', text: 'security kubernetes ingress manifest'}]));
  const [hit] = search(translated, 'sicurezza kubernetes ingress manifest zzzz');
  assert.equal(hit.name, 'sec');
  assert.equal(hit.matched, 4);
  assert.equal(hit.literal, 3);
  assert.ok(Math.abs(hit.weighted - 3.7) < 1e-9);
  assert.equal(hit.terms, 5);
});

test('strong requires two matched terms and the coverage share', () => {
  assert.equal(strong({matched: 2, weighted: 2, terms: 2}), true);
  assert.equal(strong({matched: 1, weighted: 1, terms: 2}), false);
  assert.equal(strong({matched: 3, weighted: 3, terms: 10}), true);
  assert.equal(strong({matched: 3, weighted: 2.9, terms: 10}), false);
  // Long requests are measured against at most 12 terms.
  assert.equal(strong({matched: 4, weighted: 4, terms: 40}), true);
  assert.equal(strong({matched: 3, weighted: 3, terms: 40}), false);
  assert.equal(strong({matched: 3, weighted: 3, terms: 40}, {FSR_STRONG_CAP: '10'}), true);
  assert.equal(strong({matched: 3, weighted: 3, terms: 10}, {FSR_STRONG_COVERAGE: '0.31'}), false);
  // A cap of zero is ignored (default applies); a cap of one is honoured.
  assert.equal(strong({matched: 3, weighted: 3, terms: 40}, {FSR_STRONG_CAP: '0'}), false);
  assert.equal(strong({matched: 3, weighted: 3, terms: 40}, {FSR_STRONG_CAP: '1'}), true);
});

test('search expansion table, document-frequency filter and canonical terms', t => {
  // 320 indexed rows, 10 of which contain "security": 10 / 320 is exactly 0.03125.
  const rows = [{name: 'sec', text: 'security kubernetes ingress manifest'}];
  for (let i = 0; i < 9; i++) rows.push({name: `s${i}`, text: 'security'});
  for (let i = 0; i < 10; i++) rows.push({name: `p${i}`, text: 'padding'});
  const db = openIndex(t, buildIndex(tempHome(t), rows));
  const query = 'sicurezza kubernetes ingress manifest';
  const matched = opts => search(db, query, opts).find(h => h.name === 'sec').matched;

  // The filter is off without a positive limit, and inclusive at the limit itself.
  assert.equal(matched({}), 4);
  assert.equal(matched({maxDf: '0'}), 4);
  assert.equal(matched({maxDf: '0.03125'}), 4);
  assert.equal(matched({maxDf: '0.5'}), 4);
  assert.equal(matched({maxDf: '0.03'}), 3);

  // A caller-supplied expansion table replaces the built-in one.
  assert.equal(matched({expand: new Map()}), 3);
  assert.equal(matched({expand: new Map([['sicurezza', ['manifest', 'security']]])}), 4);

  // Canonical terms widen the match even when no request word is indexed.
  const canonical = ['security kubernetes ingress manifest'];
  assert.deepEqual(search(db, 'zzqx wwvb'), []);
  assert.equal(search(db, 'zzqx wwvb', {canonical})[0].name, 'sec');
});

test('AC-02 run returns null without throwing', t => {
  const event = {prompt: PROMPT, session_id: 's'};
  const good = tempHome(t);
  buildIndex(good, [{name: 'k8s-review'}]);
  // Positive control: the same event does produce output on a healthy index.
  assert.match(run(event, 'claude', {FSR_HOME: good}).hookSpecificOutput.additionalContext, /k8s-review \(skill\)/);
  assert.equal(run(event, 'claude', {FSR_HOME: good, FSR_MODE: 'off'}), null);
  for (const prompt of [undefined, null, 42, ['review'], {}]) {
    assert.equal(run({prompt, session_id: 's'}, 'claude', {FSR_HOME: good}), null);
  }
  assert.equal(run(event, 'claude', {FSR_HOME: tempHome(t)}), null);
  const corrupt = tempHome(t);
  fs.mkdirSync(path.join(corrupt, 'index', 'claude'), {recursive: true});
  fs.writeFileSync(path.join(corrupt, 'index', 'claude', 'registry.sqlite3'), 'not a database '.repeat(100));
  assert.equal(run(event, 'claude', {FSR_HOME: corrupt}), null);

  // suggest: never any output; only a miss is logged, without the prompt text.
  const log = path.join(good, 'suggestions.jsonl');
  assert.equal(run(event, 'claude', {FSR_HOME: good, FSR_MODE: 'suggest'}), null);
  assert.equal(fs.existsSync(log), false);
  const miss = 'Zzqx, the Wibble of Plughs?';
  assert.equal(run({prompt: miss}, 'claude', {FSR_HOME: good, FSR_MODE: 'suggest'}), null);
  const raw = fs.readFileSync(log, 'utf8');
  const row = JSON.parse(raw);
  assert.deepEqual(Object.keys(row).sort(), ['agent', 'at', 'hits', 'terms']);
  assert.deepEqual(row.terms, ['zzqx', 'wibble', 'plughs']);
  assert.deepEqual(row.hits, []);
  assert.equal(raw.includes(miss), false);
});

test('run suppresses text-only requests only when the intent filter enforces', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'k8s-review'}]);
  const event = {prompt: `traduci la frase "${PROMPT}"`};
  const at = env => run(event, 'claude', {FSR_HOME: home, ...env});
  const captured = [];
  assert.equal(run(event, 'claude', {FSR_HOME: home}, snap => captured.push(snap)), null);
  assert.equal(captured.length, 1);
  assert.equal(captured[0].intent_filter.applied, true);
  assert.deepEqual(captured[0].candidates.map(c => c.name), ['k8s-review']);
  assert.deepEqual(captured[0].shown_candidates, []);
  assert.equal(at({FSR_INTENT_MODE: 'enforce'}), null);
  for (const setting of ['off', 'shadow']) {
    assert.match(at({FSR_INTENT_MODE: setting}).hookSpecificOutput.additionalContext, /k8s-review/);
  }
  // The same words as an operative request are delivered under enforcement.
  assert.ok(run({prompt: PROMPT}, 'claude', {FSR_HOME: home}));
});

const hitFor = (name, kind = 'skill', extra = {}) => ({
  name: name.replace(/^agent--/, ''), kind, staged: name, matched: 3, weighted: 3, terms: 3, ...extra,
});

// Renders in a fresh session unless one is given and returns output, context and audit.
function render(home, hits, env = {}, sessionId) {
  let audit;
  const out = renderHits(home, 'claude', hits, {session_id: sessionId}, env, info => { audit = info; });
  return {out, text: out.hookSpecificOutput.additionalContext, audit};
}
const statuses = audit => audit.bodies.map(b => [b.name, b.status]);
const bytes = text => Buffer.byteLength(text, 'utf8');

test('AC-03 renderHits delivery within budget', t => {
  const home = tempHome(t);
  writeSkill(home, 'one', `ONE ${'a'.repeat(2000)} END1`);
  writeSkill(home, 'two', `TWO ${'b'.repeat(2000)} END2`);
  writeSkill(home, 'three', 'THREE');
  const hits = [hitFor('one'), hitFor('two'), hitFor('three')];

  const full = render(home, hits);
  assert.deepEqual(statuses(full.audit), [['one', 'full'], ['two', 'full']]);
  assert.equal(full.audit.capped, false);
  assert.equal(full.audit.contextBytes, bytes(full.text));
  assert.ok(full.text.includes('END1') && full.text.includes('END2') && !full.text.includes('THREE'));

  // Exactly at the limit nothing is cut; one byte less cuts the tail.
  const size = bytes(full.text);
  const exact = render(home, hits, {FSR_INJECT_LIMIT: String(size)});
  assert.equal(exact.text, full.text);
  assert.equal(exact.audit.capped, false);
  const under = render(home, hits, {FSR_INJECT_LIMIT: String(size - 1)});
  assert.ok(bytes(under.text) <= size - 1);
  assert.equal(under.audit.capped, true);
  assert.ok(under.text.endsWith(`\n[output truncated at ${size - 1} bytes]`));
  assert.deepEqual(statuses(under.audit), [['one', 'full'], ['two', 'partial']]);

  // First body cut, second not visible at all.
  const tight = render(home, hits, {FSR_INJECT_LIMIT: '1500'});
  assert.ok(bytes(tight.text) <= 1500);
  assert.deepEqual(statuses(tight.audit), [['one', 'partial'], ['two', 'absent']]);
  assert.ok(!tight.text.includes('END1') && !tight.text.includes('TWO '));
  assert.equal(tight.audit.contextBytes, bytes(tight.text));

  // The total limit never goes below 1000 bytes.
  const floor = render(home, hits, {FSR_INJECT_LIMIT: '10'});
  assert.equal(bytes(floor.text), 1000);
  assert.ok(floor.text.endsWith('[output truncated at 1000 bytes]'));

  // A body clipped by the per-skill limit is partial even when the total is not capped.
  const clipped = render(home, [hitFor('one')], {FSR_BODY_LIMIT: '600'});
  assert.equal(clipped.audit.capped, false);
  assert.deepEqual(statuses(clipped.audit), [['one', 'partial']]);

  // The cut falls on a UTF-8 character boundary, whatever the alignment.
  writeSkill(home, 'wide', '\u20ac\u{1F600}'.repeat(600));
  for (let limit = 1000; limit < 1008; limit++) {
    const wide = render(home, [hitFor('wide')], {FSR_INJECT_LIMIT: String(limit)});
    assert.ok(bytes(wide.text) <= limit, `limit ${limit}`);
    assert.ok(bytes(wide.text) >= limit - 3, `limit ${limit}`);
    assert.equal(wide.text.includes('\uFFFD'), false, `limit ${limit}`);
  }

  // Body slots.
  assert.deepEqual(statuses(render(home, hits, {FSR_BODY_HITS: '0'}).audit), []);
  assert.deepEqual(statuses(render(home, hits, {FSR_BODY_HITS: '1'}).audit), [['one', 'full']]);
  assert.deepEqual(statuses(render(home, hits, {FSR_BODY_HITS: '2'}).audit), [['one', 'full'], ['two', 'full']]);

  // One body per session.
  assert.equal(render(home, hits, {}, 'same').audit.bodies.length, 2);
  const again = render(home, hits, {}, 'same');
  assert.deepEqual(again.audit.bodies, []);
  assert.ok(again.text.includes('one (skill)') && !again.text.includes('END1'));
  assert.equal(render(home, hits, {}, 'other').audit.bodies.length, 2);

  // Only a body present in full is recorded for the session: one cut away comes back.
  const lost = render(home, hits, {FSR_INJECT_LIMIT: String(size - 1)}, 'lost');
  assert.deepEqual(statuses(lost.audit), [['one', 'full'], ['two', 'partial']]);
  const back = render(home, hits, {}, 'lost');
  assert.deepEqual(statuses(back.audit), [['two', 'full']]);
  // The first body of a message had all the room there is: even cut, it is not sent again.
  render(home, hits, {FSR_INJECT_LIMIT: '1500'}, 'long');
  assert.deepEqual(statuses(render(home, hits, {}, 'long').audit), [['two', 'full']]);
  // A body clipped by its own limit is whole as far as it can be.
  render(home, [hitFor('two'), hitFor('one')], {FSR_BODY_LIMIT: '600'}, 'clip');
  assert.deepEqual(render(home, hits.slice(0, 2), {}, 'clip').audit.bodies, []);

  // The limit counts bodies, so a leading agent or a repeated skill takes no place.
  writeSkill(home, 'agent--lead', 'AGENT BODY', 'description: leads');
  const led = render(home, [hitFor('agent--lead', 'agent'), hitFor('one'), hitFor('two'), hitFor('three')]);
  assert.deepEqual(statuses(led.audit), [['one', 'full'], ['two', 'full']]);
  assert.ok(led.text.includes('- lead: leads') && !led.text.includes('AGENT BODY'));
  // Priority goes to the lower slot, whatever the position in the list.
  const slotted = render(home, [hitFor('one', 'skill', {bodySlot: 1}), hitFor('two', 'skill', {bodySlot: 0})],
    {FSR_BODY_HITS: '1'});
  assert.deepEqual(statuses(slotted.audit), [['two', 'full']]);
  // The same resource listed twice gets one text and takes one place.
  assert.deepEqual(statuses(render(home, [hitFor('one'), hitFor('one'), hitFor('two')]).audit),
    [['one', 'full'], ['two', 'full']]);
});

test('AC-11 the status of a body is what the final text holds, at every cut', t => {
  const home = tempHome(t);
  writeSkill(home, 'one', `${'a'.repeat(700)}#`);
  writeSkill(home, 'two', `${'b'.repeat(700)}%`);
  const hits = [hitFor('one'), hitFor('two')];
  const size = bytes(render(home, hits).text);
  for (let limit = 1000; limit <= size; limit++) {
    const {text, audit} = render(home, hits, {FSR_INJECT_LIMIT: String(limit)});
    for (const [i, [letter, end]] of [['a', '#'], ['b', '%']].entries()) {
      const shown = text.split(' ---\n')[i + 1]?.startsWith(letter);
      const wanted = text.includes(end) ? 'full' : shown ? 'partial' : 'absent';
      assert.equal(audit.bodies[i].status, wanted, `limit ${limit}, body ${i}`);
    }
  }
  // A first body that never made it into the text is not recorded.
  const agents = ['agent--x', 'agent--y', 'agent--z'];
  for (const name of agents) writeSkill(home, name, 'x', `description: ${'d'.repeat(300)}`);
  const crowded = [...agents.map(name => hitFor(name, 'agent')), hitFor('one')];
  assert.deepEqual(statuses(render(home, crowded, {FSR_INJECT_LIMIT: '1000'}, 'none').audit), [['one', 'absent']]);
  assert.deepEqual(statuses(render(home, [hitFor('one')], {}, 'none').audit), [['one', 'full']]);
});

// Every SQL statement prepared while `fn` runs.
function preparedBy(fn) {
  const {DatabaseSync} = require('node:sqlite');
  const original = DatabaseSync.prototype.prepare;
  const seen = [];
  DatabaseSync.prototype.prepare = function prepare(sql) {
    seen.push(sql);
    return original.call(this, sql);
  };
  try { fn(); } finally { DatabaseSync.prototype.prepare = original; }
  return seen;
}
const files = home => fs.readdirSync(home, {recursive: true}).map(String).sort();

test('diagnose ranks the pool and names the first loss of each candidate', t => {
  const home = tempHome(t);
  const strongText = 'review kubernetes ingress manifest staging cluster';
  buildIndex(home, [
    {name: 'aaa'}, {name: 'aab'}, {name: 'aac'}, {name: 'aad'},
    {name: 'agent--x', kind: 'agent'}, {name: 'agent--y', kind: 'agent'}, {name: 'agent--z', kind: 'agent'},
    {name: 'weak', text: `manifest ${'padding '.repeat(60)}`},
  ]);
  const event = {prompt: strongText, session_id: 's'};
  const rows = diagnose(event, 'claude', {FSR_HOME: home});
  assert.deepEqual(rows.map(r => [r.id, r.rank, r.reason]), [
    ['aaa', 1, null], ['aab', 2, null], ['aac', 3, null], ['aad', 4, 'position'],
    ['agent--x', 5, null], ['agent--y', 6, null], ['agent--z', 7, 'position'], ['weak', 8, 'threshold'],
  ]);
  assert.ok(rows.every(r => typeof r.score === 'number'));

  // A suppressed request loses what it had selected.
  const suppressed = diagnose({prompt: `traduci la frase "${strongText}"`}, 'claude', {FSR_HOME: home});
  assert.equal(suppressed.find(r => r.id === 'aaa').reason, 'suppressed');
  assert.equal(suppressed.find(r => r.id === 'weak').reason, 'threshold');
  assert.deepEqual(diagnose({prompt: 'zzqx'}, 'claude', {FSR_HOME: home}), []);
  assert.deepEqual(diagnose(event, 'claude', {FSR_HOME: tempHome(t)}), []);
});

test('diagnose reports the relative cut, the pool size and the type scope', t => {
  const relative = tempHome(t);
  buildIndex(relative, [
    {name: 'full'}, {name: 'partial', text: `kubernetes ingress ${'padding '.repeat(4)}`},
  ]);
  const cut = diagnose({prompt: PROMPT}, 'claude', {FSR_HOME: relative});
  assert.deepEqual(cut.map(r => [r.id, r.reason]), [['full', null], ['partial', 'relative']]);

  const many = tempHome(t);
  buildIndex(many, Array.from({length: 25}, (_, i) => ({name: `m${String(i).padStart(2, '0')}`})));
  assert.equal(diagnose({prompt: PROMPT}, 'claude', {FSR_HOME: many}).length, 20);

  // The coding scope removes a candidate that the plain search would have delivered.
  const scoped = tempHome(t);
  const file = buildIndex(scoped, [
    {name: 'go-review', text: 'review golang service code'},
    {name: 'other', text: 'review golang service code'},
  ]);
  addFacets(file, [['technology', 'go', 'go-review', 'skill', 'name'],
    ['activity', 'review', 'go-review', 'skill', 'name']]);
  const rows = diagnose({prompt: 'review the golang service code'}, 'claude', {FSR_HOME: scoped});
  assert.deepEqual(rows.map(r => [r.id, r.reason]), [['go-review', null], ['other', 'type']]);
});

test('diagnose draws its cuts where search does', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'a'}]);
  const {DatabaseSync} = require('node:sqlite');
  const original = DatabaseSync.prototype.prepare;
  // Exact scores: the fourth sits on both the absolute threshold and the relative cut.
  const rows = [['a', -20], ['b', -19], ['c', -18], ['d', -12]].map(([name, score]) => ({id: name, name, score}));
  t.mock.method(DatabaseSync.prototype, 'prepare', function prepare(sql) {
    if (!sql.includes('bm25(capability_fts')) return original.call(this, sql);
    return {all: (...args) => (sql.includes("'agent--%'") ? [] : rows.slice(0, args.at(-1)))};
  });
  assert.deepEqual(diagnose({prompt: PROMPT}, 'claude', {FSR_HOME: home}).map(r => r.reason),
    [null, null, null, 'position']);
});

test('diagnose writes nothing and adds no query to the normal path', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'k8s-review'}]);
  writeSkill(home, 'k8s-review', 'BODY');
  const env = {FSR_HOME: home, FSR_MODE: 'suggest'};
  const before = files(home);
  assert.equal(diagnose({prompt: PROMPT, session_id: 'x'}, 'claude', env)[0].reason, null);
  diagnose({prompt: 'Zzqx, the Wibble of Plughs?', session_id: 'x'}, 'claude', env);
  assert.deepEqual(files(home), before);

  const normal = preparedBy(() => run({prompt: PROMPT}, 'claude', {FSR_HOME: home}));
  const diagnostic = preparedBy(() => diagnose({prompt: PROMPT}, 'claude', {FSR_HOME: home}));
  assert.ok(diagnostic.length > normal.length);
  const pool = diagnostic.filter(sql => !normal.includes(sql));
  assert.ok(pool.length >= 1);
  assert.equal(normal.some(sql => pool.includes(sql)), false);
  // Exactly the queries of the previous release on this path: global and agent rankings, coverage probe.
  assert.equal(normal.filter(sql => sql.includes('bm25(capability_fts')).length, 2);
});

const TYPED = 'use the command to review the kubernetes ingress manifest staging cluster';
const WEAKER = `review kubernetes ingress manifest staging cluster ${'padding '.repeat(3)}`;

function typedHome(t, rows, {types = true, override} = {}) {
  const home = tempHome(t);
  const file = buildIndex(home, rows);
  if (types) addTypes(file, override);
  for (const {name} of rows) writeSkill(home, name, `BODY ${name}`);
  return home;
}
const TYPED_ROWS = [{name: 'aa1'}, {name: 'aa2'}, {name: 'aa3'},
  {name: 'cmd--ingress-review', kind: 'command', text: WEAKER}];

// The delivered output and what the capture saw.
function deliver(home, prompt, env = {}) {
  let snapshot;
  const out = run({prompt}, 'claude', {FSR_HOME: home, ...env}, value => { snapshot = value; });
  return {text: out?.hookSpecificOutput.additionalContext ?? '', snapshot, ids: snapshot?.shown_candidates};
}

test('AC-01 the requested type takes the first place and replaces the weakest other type', t => {
  const home = typedHome(t, TYPED_ROWS);
  const applied = deliver(home, TYPED, {FSR_TYPE_MODE: 'apply'});
  assert.deepEqual(applied.ids, ['cmd--ingress-review', 'aa1', 'aa2']);
  // The promoted command gets no body; the bodies are the ones of the original selection that remain.
  assert.equal(applied.text.includes('BODY cmd--ingress-review'), false);
  assert.ok(applied.text.includes('BODY aa1') && applied.text.includes('BODY aa2'));
  assert.deepEqual(applied.snapshot.type_selection,
    {mode: 'apply', kind: 'command', added: ['cmd--ingress-review'], removed: ['aa3'],
      order: ['cmd--ingress-review', 'aa1', 'aa2']});
  // AC-03: no more names than before.
  assert.equal(applied.ids.length, deliver(home, TYPED, {FSR_TYPE_MODE: 'off'}).ids.length);
  // diagnose tells the replaced candidate apart.
  const rows = diagnose({prompt: TYPED}, 'claude', {FSR_HOME: home, FSR_TYPE_MODE: 'apply'});
  assert.equal(rows.find(r => r.id === 'aa3').reason, 'type');
});

test('a promoted hit that was already selected gets no new body', t => {
  const home = typedHome(t, [{name: 'aa1'}, {name: 'aa2'},
    {name: 'cmd--ingress-review', kind: 'command', text: WEAKER}]);
  const applied = deliver(home, TYPED, {FSR_TYPE_MODE: 'apply'});
  assert.deepEqual(applied.ids, ['cmd--ingress-review', 'aa1', 'aa2']);
  assert.equal(applied.text.includes('BODY cmd--ingress-review'), false);
  assert.ok(applied.text.includes('BODY aa1') && applied.text.includes('BODY aa2'));
});

test('the original body slot follows its hit down, and an unlisted type row is ignored', t => {
  const home = typedHome(t, TYPED_ROWS);
  const one = deliver(home, TYPED, {FSR_TYPE_MODE: 'apply', FSR_BODY_HITS: '1'});
  assert.deepEqual(one.ids, ['cmd--ingress-review', 'aa1', 'aa2']);
  assert.ok(one.text.includes('BODY aa1') && !one.text.includes('BODY aa2'));
  // A row of the table that sources.json does not know does not disable the others.
  withDb(path.join(home, 'index', 'claude', 'registry.sqlite3'), db =>
    db.exec("INSERT INTO fsr_resource_types VALUES ('cmd--ghost', 'ghost', 'command', 'user')"));
  assert.equal(deliver(home, TYPED, {FSR_TYPE_MODE: 'apply'}).ids[0], 'cmd--ingress-review');
});

test('technology and action order the typed candidates, title before description', t => {
  const text = 'kubernetes ingress manifest staging cluster';
  const home = typedHome(t, [
    {name: 'cmd--alpha', kind: 'command', text: `${text} review`},
    {name: 'cmd--ingress-review', kind: 'command', text: `${text} padding padding`},
    {name: 'cmd--kubernetes-review', kind: 'command', text: `${text} padding padding padding`},
    {name: 'cmd--helm-review', kind: 'command', text: `${text} review`},
  ]);
  assert.equal(deliver(home, TYPED, {FSR_TYPE_MODE: 'apply'}).ids[0], 'cmd--kubernetes-review');
});

test('a candidate without technology or action evidence keeps the original order', t => {
  const text = 'kubernetes ingress manifest staging cluster';
  const home = typedHome(t, [{name: 'aa1', text},
    {name: 'cmd--notes', kind: 'command', text: 'ingress manifest staging cluster'}]);
  const applied = deliver(home, TYPED, {FSR_TYPE_MODE: 'apply'});
  assert.deepEqual(applied.ids, ['aa1', 'cmd--notes']);
  assert.equal(applied.snapshot.type_selection, undefined);
});

test('evidence that disagrees keeps the original order: action alone does not beat the technology', t => {
  const text = 'ingress manifest staging cluster';
  const home = typedHome(t, [{name: 'kubernetes-checks', text: `kubernetes ${text}`},
    {name: 'cmd--audit-review', kind: 'command', text}]);
  const applied = deliver(home, TYPED, {FSR_TYPE_MODE: 'apply'});
  assert.deepEqual(applied.ids, ['kubernetes-checks', 'cmd--audit-review']);
  assert.equal(applied.snapshot.type_selection, undefined);
});

test('AC-04 AC-05 off, shadow, default and old or incoherent indexes', t => {
  const home = typedHome(t, TYPED_ROWS);
  const off = deliver(home, TYPED, {FSR_TYPE_MODE: 'off'});
  // apply is the default.
  assert.equal(deliver(home, TYPED).text, deliver(home, TYPED, {FSR_TYPE_MODE: 'apply'}).text);
  assert.deepEqual(off.ids, ['aa1', 'aa2', 'aa3']);
  assert.equal(off.snapshot.type_selection, undefined);
  const shadow = deliver(home, TYPED, {FSR_TYPE_MODE: 'shadow'});
  assert.equal(shadow.text, off.text);
  assert.deepEqual(shadow.ids, off.ids);
  assert.equal(shadow.snapshot.type_selection.mode, 'shadow');
  assert.deepEqual(shadow.snapshot.type_selection.added, ['cmd--ingress-review']);
  // Without a capture the shadow mode does not even look.
  const env = mode => ({FSR_HOME: home, FSR_TYPE_MODE: mode});
  const sqlOf = mode => preparedBy(() => run({prompt: TYPED}, 'claude', env(mode)));
  assert.deepEqual(sqlOf('shadow'), sqlOf('off'));
  assert.ok(sqlOf('apply').some(sql => sql.includes('fsr_resource_types')));

  for (const options of [{types: false}, {override: {'cmd--ingress-review': 'skill'}}]) {
    const old = typedHome(t, TYPED_ROWS, options);
    const result = deliver(old, TYPED, {FSR_TYPE_MODE: 'apply'});
    // The hook writes paths with forward slashes on every platform.
    const slashed = value => value.replaceAll('\\', '/');
    assert.equal(result.text, off.text.replaceAll(slashed(home), slashed(old)));
    assert.deepEqual(result.ids, off.ids);
  }
});

test('sources.json is read once per event', t => {
  const home = typedHome(t, TYPED_ROWS);
  const original = fs.readFileSync;
  let reads = 0;
  fs.readFileSync = (file, ...rest) => {
    if (String(file).endsWith('sources.json')) reads++;
    return original(file, ...rest);
  };
  try { run({prompt: TYPED}, 'claude', {FSR_HOME: home, FSR_TYPE_MODE: 'apply'}); }
  finally { fs.readFileSync = original; }
  assert.equal(reads, 1);
});

// Only its title supports the request, and one shared word keeps its score under the threshold.
const FAINT = {name: 'cmd--terraform-drift', kind: 'command', text: `terraform ${'padding '.repeat(30)}`};
const FAINT_ASK = 'use the command to inspect terraform drift before friday';

test('AC-06 AC-08 an empty selection gets the one supported resource of the type, without its body', t => {
  const home = typedHome(t, [FAINT]);
  assert.equal(deliver(home, FAINT_ASK, {FSR_TYPE_MODE: 'off'}).text, '');
  const applied = deliver(home, FAINT_ASK);
  assert.deepEqual(applied.ids, ['cmd--terraform-drift']);
  assert.equal(applied.text.includes('BODY'), false);
  assert.deepEqual(applied.snapshot.type_selection.added, ['cmd--terraform-drift']);
  // The intent filter still has the last word on what is shown.
  assert.equal(deliver(home, `translate the sentence "${FAINT_ASK}"`).text, '');
});

test('AC-06 the score cuts stay in force without anyScore', t => {
  assert.deepEqual(names(search(scored([['a', -1], ['b', -0.1]]), 'alpha beta', {anyScore: true})), ['a', 'b']);
  assert.deepEqual(cut([['a', -1], ['b', -0.1]]), []);
  const home = typedHome(t, [FAINT]);
  const db = openIndex(t, path.join(home, 'index', 'claude', 'registry.sqlite3'));
  assert.deepEqual(search(db, FAINT_ASK), []);
});

test('by default a translation found all over the catalog is dropped, never on a few rows', t => {
  // `security` rows plus 300 filler rows; `extra` more rows without it.
  const matched = (security, extra, opts = {}) => {
    const rows = [{name: 'sec', text: 'security kubernetes ingress manifest'}];
    for (let i = 1; i < security; i++) rows.push({name: `s${i}`, text: 'security'});
    for (let i = 0; i < extra; i++) rows.push({name: `p${i}`, text: 'padding'});
    const db = openIndex(t, buildIndex(tempHome(t), rows));
    return search(db, 'sicurezza kubernetes ingress manifest', opts).find(h => h.name === 'sec').matched;
  };
  // Up to 20 rows stay whatever their share.
  assert.equal(matched(20, 0), 4);
  assert.equal(matched(21, 0), 3);
  // Above the floor the share decides: 5% of 600 rows is 30.
  assert.equal(matched(30, 270), 4);
  assert.equal(matched(31, 269), 3);
  // A chosen limit has no floor, and 0 turns the filter off.
  assert.equal(matched(10, 0, {maxDf: '0.01'}), 3);
  assert.equal(matched(1, 0, {maxDf: '0.001'}), 3);
  assert.equal(matched(21, 0, {maxDf: '0'}), 4);
  const saved = {...process.env};
  t.after(() => { process.env = saved; });
  process.env.FSR_EXPAND = 'base';
  assert.equal(matched(21, 0), 4);
  delete process.env.FSR_EXPAND;
  process.env.FSR_EXPAND_MAX_DF = '0.5';
  assert.equal(matched(21, 0), 4);
  process.env.FSR_EXPAND_MAX_DF = '';
  assert.equal(matched(21, 0), 4);
});

test('without a row count no translation is dropped', () => {
  const db = {prepare: sql => ({
    all: term => (sql.includes('bm25') ? [{id: 'a', name: 'a', kind: 'skill', score: -50}]
      : term === '"security"' ? [{id: 'a'}] : []),
    get: () => undefined,
  })};
  assert.equal(search(db, 'sicurezza zzqx')[0].matched, 1);
});

test('the rows that hold a term are read once per connection', () => {
  const read = [];
  const db = {prepare: sql => ({
    all: term => {
      if (sql.includes('bm25')) return ['a', 'b'].map(name => ({id: name, name, kind: 'skill', score: -50}));
      read.push(term);
      return term === '"alpha"' ? [{id: 'b'}] : [{id: 'a'}, {id: 'b'}];
    },
    get: () => undefined,
  })};
  const counts = () => search(db, 'alpha beta').map(hit => [hit.name, hit.matched]);
  assert.deepEqual(counts(), [['a', 1], ['b', 2]]);
  assert.deepEqual(counts(), [['a', 1], ['b', 2]]);
  assert.deepEqual(read, ['"alpha"', '"beta"']);
});


test('a directory is inside the indexed project only by whole path segments', () => {
  const {within} = require('../src/fastskillretrieval/assets/fsr-hook.cjs');
  const posix = require('node:path').posix, win32 = require('node:path').win32;
  for (const dir of ['/a/proj', '/a/proj/', '/a/proj/sub/deep', '/a/proj/..hidden']) {
    assert.equal(within('/a/proj', dir, posix), true, dir);
  }
  for (const dir of ['/a', '/a/proj2', '/a/Proj', '/a/proj/../other', '/b/a/proj']) {
    assert.equal(within('/a/proj', dir, posix), false, dir);
  }
  // Windows: no case, either separator; another drive or share is outside.
  for (const dir of ['c:\\a\\PROJ', 'C:/A/Proj/Sub', 'C:\\a\\proj\\']) {
    assert.equal(within('C:\\a\\proj', dir, win32), true, dir);
  }
  for (const dir of ['C:\\a\\proj2', 'D:\\a\\proj', '\\\\server\\share\\a\\proj', 'C:\\a']) {
    assert.equal(within('C:\\a\\proj', dir, win32), false, dir);
  }
});

test('a word whose translations are all too common is searched without them', t => {
  const file = buildIndex(tempHome(t), [{name: 'aa1', text: 'alpha beta'}]);
  const db = openIndex(t, file);
  // "unrelated" is in every filler row.
  const opts = {expand: [['alpha', ['unrelated']]], maxDf: '0.1'};
  assert.deepEqual(search(db, 'alpha beta', opts).map(hit => hit.name), ['aa1']);
});

test('forecasts follow the intent filter and suggest mode, without touching the delivery', t => {
  const home = tempHome(t);
  const file = buildIndex(home, [{name: 'go-review', text: 'golang service code review'}]);
  addTypes(file);
  addFacets(file, [['technology', 'go', 'go-review', 'skill', 'name']]);
  const intent = require(path.join(ASSETS, 'fsr-intent.cjs'));
  const forecast = env => {
    let snapshot;
    const out = run({prompt: 'golang service code'}, 'claude', {FSR_HOME: home, ...env}, value => { snapshot = value; });
    return {out, snapshot};
  };
  t.mock.method(intent, 'evaluate', () => ({decision: 'suppress', reason: 'text_only'}));
  const suppressed = forecast({FSR_CODING_FALLBACK: 'shadow'});
  assert.equal(suppressed.out, null);
  assert.deepEqual(suppressed.snapshot.coding_taxonomy.partial.shadow,
    {shown_candidates: [], delivery: {bodies: [], contextBytes: 0, capped: false}});
  const suggest = forecast({FSR_MODE: 'suggest', FSR_CANDIDATE_MODE: 'shadow'});
  assert.equal(suggest.out, null);
  assert.deepEqual(suggest.snapshot.candidates.map(hit => hit.id), ['go-review']);
  assert.ok(!JSON.stringify(suggest.snapshot.candidate_shadow).includes('go-review'));
});

test('a distilled index that fails at lookup, or is not there, leaves the base catalogue', t => {
  const home = tempHome(t);
  buildIndex(home, [{name: 'base-skill'}]);
  const project = tempHome(t);
  const generation = 'a'.repeat(12);
  const root = path.join(project, '.fsr', 'experimental-index');
  const dir = path.join(root, 'g', generation, 'index', 'claude');
  fs.mkdirSync(path.join(project, '.git'));
  fs.mkdirSync(path.join(root, 'g', generation, 'sources', 'claude'), {recursive: true});
  fs.mkdirSync(dir, {recursive: true});
  fs.writeFileSync(path.join(root, 'current.json'), JSON.stringify({version: 1, generation}));
  fs.writeFileSync(path.join(dir, 'index.json'), JSON.stringify({generation, signature: 'b'.repeat(64)}));
  fs.writeFileSync(path.join(dir, 'sources.json'), '{}');
  fs.writeFileSync(path.join(dir, 'distilled-cues.json'), '{}');
  // Readable enough to be selected, without the columns a search needs.
  withDb(path.join(dir, 'registry.sqlite3'), db => db.exec('CREATE TABLE capabilities(id TEXT);'
    + 'CREATE VIRTUAL TABLE capability_fts USING fts5(capability_id)'));
  const env = {FSR_HOME: home, FSR_DISTILLED_INDEX: '1', FSR_INTENT_MODE: 'off'};
  const {resolveIndexProfile} = require(path.join(ASSETS, 'fsr-index-profile.cjs'));
  assert.equal(resolveIndexProfile(home, 'claude', {cwd: project}, env).profile, 'distilled');
  let profile;
  const out = run({prompt: PROMPT, cwd: project}, 'claude', env, value => { profile = value.index_profile; });
  assert.match(out.hookSpecificOutput.additionalContext, /base-skill/);
  assert.equal(profile, 'base');
  fs.rmSync(path.join(root, 'g'), {recursive: true});
  assert.deepEqual(resolveIndexProfile(home, 'claude', {cwd: project}, env), {home, profile: 'base'});
});
