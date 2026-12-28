'use strict';
// Runs the real prompt hook on every case of a v2 case set and writes the rows of a report.
// Usage: node scripts/release_eval.cjs --cases F --home FSR_HOME --out R [--arm N] [--env K=V]...
// Each case is one real hook process (the measured one) plus one instrumented call for the
// candidates; the two delivered contexts must be identical. Learning is off, no session id is
// sent, and the report holds no prompt and no path. Verify it with scripts/release_gate.py.
const fs = require('node:fs');
const path = require('node:path');
const {createHash} = require('node:crypto');
const {spawnSync, execFileSync} = require('node:child_process');

const ROOT = path.join(__dirname, '..');
const ASSETS = path.join(ROOT, 'src', 'fastskillretrieval', 'assets');
const ENTRY = path.join(ASSETS, 'fsr-hook.cjs');
const hook = require(ENTRY);
const TIMEOUT_MS = 10000;
const HEADER = 'installed tools possibly relevant to this request (use only if they fit): ';
const AGENTS = '\nAgents for this request (Agent tool, subagent_type = name):\n';
const RESERVED = ['FSR_HOME', 'FSR_LEARNING_MODE', 'FSR_MODE'];

const sha256 = data => createHash('sha256').update(data).digest('hex');
// Line endings are normalised so that a checkout does not change a fingerprint.
const fileDigest = file => sha256(Buffer.from(
  fs.readFileSync(file).toString('latin1').replaceAll('\r\n', '\n'), 'latin1'));
const treeDigest = (dir, names) => sha256(names.map(name =>
  `${name}\0${fileDigest(path.join(dir, name))}\n`).join(''));

function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  if (value && typeof value === 'object') {
    return `{${Object.keys(value).sort()
      .map(key => `${JSON.stringify(key)}:${canonical(value[key])}`).join(',')}}`;
  }
  return JSON.stringify(value);
}

// The bullet rows of the agent descriptions in the delivered text.
function describedRows(text) {
  const rows = [];
  const at = text.indexOf(AGENTS);
  if (at < 0) return rows;
  for (const row of text.slice(at + AGENTS.length).split('\n')) {
    if (!row.startsWith('- ')) break;
    rows.push(row);
  }
  return rows;
}

// How the name list writes this resource at `position`; undefined when it is not there.
function labelAt(line, position, name, kind) {
  return [`${name} (${kind})`, `${name} (${kind}, invoke with the Skill tool)`]
    .find(item => line.startsWith(item, position)
      && ['', ', '].includes(line.slice(position + item.length, position + item.length + 2)));
}

// What came with a listed resource: the state of its body and, for an agent, its description.
function resourceRow({id, name, kind}, delivery, described) {
  return {id, kind, body: delivery.bodies.find(b => b.name === id)?.status ?? 'none',
    described: kind === 'agent' && described.some(row => row.startsWith(`- ${name}: `))};
}

// The resources whose name really is in the delivered text, in order, with what came with them.
function visibleResources(text, shown, delivery) {
  if (!text) return [];
  const start = text.indexOf(HEADER);
  if (start < 0) throw new Error('unknown_format');
  const line = text.slice(start + HEADER.length).split('\n')[0];
  const described = describedRows(text);
  const visible = [];
  let position = 0;
  for (const resource of shown) {
    const label = labelAt(line, position, resource.name, resource.kind);
    if (!label) break;
    position += label.length + 2;
    visible.push(resourceRow(resource, delivery, described));
  }
  // Only a truncated context may hide a name; anything else is a format this parser misreads.
  if (!delivery.capped && visible.length !== shown.length) throw new Error('unknown_format');
  return visible;
}

// hook.run in this process, under the same FSR_* variables as the measured process.
function instrumented(event, env) {
  const saved = {...process.env};
  const swap = next => {
    for (const key of Object.keys(process.env)) if (key.startsWith('FSR_')) delete process.env[key];
    for (const [key, value] of Object.entries(next)) {
      if (key.startsWith('FSR_')) process.env[key] = value;
    }
  };
  swap(env);
  try {
    let snapshot;
    const out = hook.run(event, 'claude', env, value => { snapshot = value; });
    const pool = hook.diagnose ? hook.diagnose(event, 'claude', env)
      .slice(0, 20).map(item => item.id) : null;
    return {snapshot, text: out?.hookSpecificOutput?.additionalContext || '', pool};
  } finally { swap(saved); }
}

function hookEnv(home, extra) {
  const env = Object.fromEntries(
    Object.entries(process.env).filter(([key]) => !key.startsWith('FSR_')));
  return {...env, ...extra, FSR_HOME: home, FSR_LEARNING_MODE: 'off'};
}

// Why the measured process gave no result, as [error, status]; null when it did.
function processFailure(child) {
  if (child.error?.code === 'ETIMEDOUT') return ['timeout', 'timeout'];
  if (child.status !== 0) return [`exit:${child.status}`];
  return null;
}

// What the instrumented call says about the context the measured process delivered.
function observed(delivered, snapshot, pool) {
  const byId = new Map(snapshot.candidates.map(hit => [hit.id, hit]));
  const shown = snapshot.shown_candidates.map(id => byId.get(id));
  return {
    visible: visibleResources(delivered, shown, snapshot.delivery),
    suppression: {suppressed: Boolean(snapshot.intent_filter.applied),
      decision: snapshot.intent_filter.decision ?? null,
      reason: snapshot.intent_filter.reason ?? null},
    candidates: snapshot.candidates.map(({id, kind}) => ({id, kind})),
    route: snapshot.retrieval_route ?? null,
    pool,
    contextBytes: Buffer.byteLength(delivered),
  };
}

function evaluateCase(item, {env, timeoutMs = TIMEOUT_MS}) {
  const event = {hook_event_name: 'UserPromptSubmit', prompt: item.prompt, cwd: ROOT};
  const row = {id: item.id, status: 'ok', error: null, visible: [],
    suppression: {suppressed: false, decision: null, reason: null},
    candidates: [], route: null, pool: null, contextBytes: 0, ms: 0, stderr: false};
  const fail = (error, status = 'error') => Object.assign(row, {status, error});
  const start = performance.now();
  const child = spawnSync(process.execPath, [ENTRY, 'claude'],
    {input: JSON.stringify(event), encoding: 'utf8', env, cwd: ROOT, timeout: timeoutMs});
  row.ms = Math.ceil(performance.now() - start);
  row.stderr = Boolean(child.stderr);
  const failure = processFailure(child);
  if (failure) return fail(...failure);
  try {
    const delivered = child.stdout.trim()
      ? JSON.parse(child.stdout).hookSpecificOutput?.additionalContext || '' : '';
    const {snapshot, text, pool} = instrumented(event, env);
    // The hook swallows its own failures: no snapshot means it failed, not that it abstained.
    if (!snapshot) return fail('no_capture');
    if (delivered !== text) return fail('context_mismatch');
    Object.assign(row, observed(delivered, snapshot, pool));
  } catch (error) {
    return fail(error.message === 'unknown_format' ? 'unknown_format' : 'bad_output');
  }
  return row;
}

// Maximum bipartite matching between groups and visible ids.
function covered(groups, shown, shared) {
  if (shared) return groups.every(group => group.some(id => shown.has(id)));
  const owner = new Map();
  const assign = (index, seen) => groups[index].some(id => {
    if (!shown.has(id) || seen.has(id)) return false;
    seen.add(id);
    if (owner.has(id) && !assign(owner.get(id), seen)) return false;
    owner.set(id, index);
    return true;
  });
  return groups.every((_, index) => assign(index, new Set()));
}

// The hit or miss of one answered case.
function score(total, item, ids) {
  if (item.request === 'single') {
    if (item.groups[0].includes(ids[0])) total.top1++;
    if (ids.slice(0, 3).some(id => item.groups[0].includes(id))) total.top3++;
  } else if (item.request === 'compound') {
    if (covered(item.groups, new Set(ids), item.allow_shared)) total.complete++;
  } else if (ids.length) total.false_positives++;
}

// Integer counts only; release_gate.py recomputes them and rejects any difference.
function summarize(cases, rows) {
  const summary = {};
  for (const [i, item] of cases.entries()) {
    const total = summary[item.lang] ??= {cases: 0, single: 0, compound: 0, negative: 0,
      errors: 0, top1: 0, top3: 0, complete: 0, false_positives: 0};
    const ok = rows[i].status === 'ok';
    total.cases++;
    total[item.request]++;
    if (!ok) total.errors++;
    score(total, item, ok ? rows[i].visible.map(v => v.id) : []);
  }
  return summary;
}

// What a set must declare before any of its cases is read.
function rejectSet(document) {
  if (document.version !== 2 || document.kind !== 'cases') throw new Error('not a v2 case set');
  if (document.set.split === 'blind' && document.set.consulted !== false) {
    throw new Error('blind set already consulted');
  }
}

// The checks that must stop a run before it consumes a set (AC-06).
function rejectCases(document) {
  rejectSet(document);
  const ids = new Set(), prompts = new Set(), families = new Map();
  for (const item of document.cases) {
    const prompt = item.prompt.normalize('NFC').toLowerCase().trim().replace(/\s+/g, ' ');
    if (ids.has(item.id) || prompts.has(prompt)) throw new Error(`duplicate case ${item.id}`);
    ids.add(item.id);
    prompts.add(prompt);
    if ((families.get(item.family) ?? item.split) !== item.split) {
      throw new Error(`family in several partitions: ${item.family}`);
    }
    families.set(item.family, item.split);
  }
}

function fingerprints(casesFile, home, extra) {
  const index = path.join(home, 'index', 'claude');
  const selector = fs.readdirSync(ASSETS, {recursive: true})
    .map(name => name.replaceAll('\\', '/'))
    .filter(name => /\.(cjs|json)$/.test(name)).sort();
  return {
    cases: fileDigest(casesFile),
    registry: sha256(fs.readFileSync(path.join(index, 'registry.sqlite3'))),
    sources: sha256(fs.readFileSync(path.join(index, 'sources.json'))),
    selector: treeDigest(ASSETS, selector),
    config: sha256(canonical(extra)),
    evaluator: treeDigest(__dirname, ['release_eval.cjs', 'release_gate.py']),
    dependencies: fileDigest(path.join(ROOT, 'uv.lock')),
  };
}

function parseArgs(argv) {
  const options = {arm: 'default', env: {}};
  for (let i = 0; i < argv.length; i += 2) {
    const [flag, value] = [argv[i], argv[i + 1]];
    if (value === undefined) throw new Error(`missing value for ${flag}`);
    if (['--cases', '--home', '--out', '--arm'].includes(flag)) options[flag.slice(2)] = value;
    else if (flag === '--env') {
      const at = value.indexOf('=');
      const key = value.slice(0, at);
      if (at < 1 || RESERVED.includes(key)) throw new Error(`--env cannot set ${value}`);
      options.env[key] = value.slice(at + 1);
    } else throw new Error(`unknown option ${flag}`);
  }
  for (const key of ['cases', 'home', 'out']) {
    if (!options[key]) throw new Error(`--${key} is required`);
  }
  return options;
}

function main(argv) {
  const options = parseArgs(argv);
  const home = path.resolve(options.home);
  const document = JSON.parse(fs.readFileSync(options.cases, 'utf8'));
  rejectCases(document);
  const prints = fingerprints(options.cases, home, options.env);
  const env = hookEnv(home, options.env);
  const rows = document.cases.map(item => evaluateCase(item, {env}));
  const report = {version: 2, kind: 'report',
    meta: {arm: options.arm, platform: process.platform, node: process.version,
      head: execFileSync('git', ['rev-parse', 'HEAD'], {cwd: ROOT, encoding: 'utf8'}).trim(),
      fingerprints: prints},
    rows_sha256: sha256(canonical(rows)), summary: summarize(document.cases, rows), rows};
  fs.writeFileSync(options.out, JSON.stringify(report, null, 1) + '\n');
  const errors = rows.filter(row => row.status !== 'ok').length;
  console.log(`${rows.length} cases, ${errors} errors`);
  return errors ? 1 : 0;
}

if (require.main === module) {
  try { process.exitCode = main(process.argv.slice(2)); }
  catch (error) {
    console.error(`release_eval: ${error.message}`);
    process.exitCode = 2;
  }
}
module.exports = {visibleResources, evaluateCase, hookEnv, covered, summarize, rejectCases,
  parseArgs, canonical};
