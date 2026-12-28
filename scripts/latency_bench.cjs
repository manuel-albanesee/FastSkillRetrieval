'use strict';
// Times the real prompt hook from before the spawn to the whole stdout and the exit.
// Usage: node scripts/latency_bench.cjs --home FSR_HOME --out R [--n 1000] [--turns 10]
//          [--block i/k] [--cases F] [--timeout ms] [--profile N] [--note TEXT] [--env K=V]...
//        node scripts/latency_bench.cjs --merge block.json... (repeat the flag) --out R
// The home is copied to a temporary directory: the given one is never written. A run with any
// error or timeout is invalid and has no percentiles. The report holds no prompt and no path.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {createHash} = require('node:crypto');
const {spawnSync, execFileSync} = require('node:child_process');
const release = require('./release_eval.cjs');

const ROOT = path.join(__dirname, '..');
const ASSETS = path.join(ROOT, 'src', 'fastskillretrieval', 'assets');
const ENTRY = path.join(ASSETS, 'fsr-hook.cjs');
const CASES = ['hook_eval_cases.json', 'hook_eval_cases_it.json']
  .map(name => path.join(__dirname, name));
const SERIES = ['single', 'multi'];
const REFERENCE_SAMPLES = 1000;

const sha256 = data => createHash('sha256').update(data).digest('hex');
const elapsed = start => Number(process.hrtime.bigint() - start) / 1e6;

function percentile(values, q) {
  if (!values.length) return null;
  return [...values].sort((a, b) => a - b)[Math.ceil(q * values.length) - 1];
}

const quantiles = values => ({p50: percentile(values, 0.5), p95: percentile(values, 0.95),
  p99: percentile(values, 0.99)});

function summarize(samples, broken) {
  const reasons = {};
  for (const {status} of samples) if (status !== 'ok') reasons[status] = (reasons[status] || 0) + 1;
  const timeouts = reasons.timeout || 0;
  const errors = Object.values(reasons).reduce((a, b) => a + b, 0) - timeouts;
  // Every sample is in the percentiles, or there are none: a fast failure cannot improve them.
  const times = broken || errors || timeouts ? [] : samples.map(s => s.ms);
  return {n: samples.length, errors, timeouts, reasons, ...quantiles(times)};
}

function environment(home, extra) {
  return {...release.hookEnv(home, extra), HOME: home, USERPROFILE: home};
}

function measure({entry, env, prompt, session, timeoutMs, answers}) {
  const input = JSON.stringify({hook_event_name: 'UserPromptSubmit', prompt, cwd: ROOT,
    session_id: session});
  const start = process.hrtime.bigint();
  const child = spawnSync(process.execPath, [entry, 'claude'],
    {input, encoding: 'utf8', env, cwd: ROOT, timeout: timeoutMs});
  const ms = elapsed(start);
  let status = 'ok';
  if (child.error?.code === 'ETIMEDOUT') status = 'timeout';
  else if (child.status !== 0) status = `exit:${child.status ?? child.signal}`;
  else if (!child.stdout.trim()) status = answers ? 'silent_failure' : 'ok';
  else {
    try { JSON.parse(child.stdout); } catch { status = 'bad_output'; }
  }
  return {ms: Math.round(ms * 1000) / 1000, status};
}

// Block i of k takes whole sessions, so deduplication behaves as in an undivided run.
function plan(series, {n, turns, block, blocks}) {
  const size = series === 'multi' ? turns : 1;
  return Array.from({length: n}, (_, i) => ({i, session: Math.floor(i / size), turn: i % size}))
    .filter(item => item.session % blocks === block - 1);
}

function indexDir(home) {
  const active = require(path.join(ASSETS, 'fsr-index-profile.cjs')).resolveGeneration(home, 'claude');
  return path.join(active, 'index', 'claude');
}

function describeIndex(home) {
  const dir = indexDir(home);
  const file = path.join(dir, 'registry.sqlite3');
  const digest = name => {
    try { return sha256(fs.readFileSync(path.join(dir, name))); } catch { return null; }
  };
  let size = null;
  try {
    const {DatabaseSync} = require('node:sqlite');
    const db = new DatabaseSync(file, {readOnly: true});
    try { size = db.prepare('SELECT count(*) AS n FROM capabilities').get().n; } finally { db.close(); }
  } catch { /* the preflight reports a broken index */ }
  return {size, registry: digest('registry.sqlite3'), sources: digest('sources.json')};
}

function assetsDigest() {
  const names = fs.readdirSync(ASSETS).filter(name => /\.(cjs|json)$/.test(name)).sort();
  return sha256(names.map(name => sha256(fs.readFileSync(path.join(ASSETS, name)))).join(''));
}

function describeRun(home, prompts, options) {
  const index = describeIndex(home);
  const git = args => execFileSync('git', args, {cwd: ROOT, encoding: 'utf8'}).trim();
  const {n, turns, timeoutMs, env, note} = options;
  return {platform: process.platform, release: os.release(), arch: process.arch,
    cpu: os.cpus()[0]?.model ?? null, cpus: os.cpus().length,
    memory_gb: Math.round(os.totalmem() / 2 ** 30), node: process.version,
    head: git(['rev-parse', 'HEAD']), dirty: git(['status', '--porcelain']) !== '',
    catalog_size: index.size, n, turns, timeout_ms: timeoutMs, env, note,
    fingerprints: {registry: index.registry, sources: index.sources, hook: assetsDigest(),
      prompts: sha256(JSON.stringify(prompts)), bench: sha256(fs.readFileSync(__filename))}};
}

function conclude(meta, samples, preflight, phases, extra) {
  const complete = SERIES.every(name => samples[name].length === meta.n
    && new Set(samples[name].map(s => s.i)).size === meta.n);
  const problems = [...extra];
  if (!complete && !problems.length) problems.push('incomplete');
  const series = Object.fromEntries(SERIES.map(name =>
    [name, summarize(samples[name], preflight.length > 0)]));
  const valid = !problems.length && !preflight.length
    && SERIES.every(name => !series[name].errors && !series[name].timeouts);
  return {version: 1, kind: 'latency', valid, reference_run: valid && meta.n >= REFERENCE_SAMPLES,
    problems, preflight_errors: preflight, meta, series, phases, samples};
}

// Phases are timed again in a process of their own, never inside the measured one.
function phaseChild(home, prompt) {
  const times = {};
  const timed = (name, work) => {
    const start = process.hrtime.bigint();
    const value = work();
    times[name] = elapsed(start);
    return value;
  };
  const hook = timed('hook_load', () => require(ENTRY));
  const dir = indexDir(home);
  const db = timed('sqlite_open', () => {
    const {DatabaseSync} = require('node:sqlite');
    const opened = new DatabaseSync(path.join(dir, 'registry.sqlite3'), {readOnly: true});
    opened.prepare('SELECT count(*) FROM capabilities').get();
    return opened;
  });
  timed('sources', () => JSON.parse(fs.readFileSync(path.join(dir, 'sources.json'), 'utf8')));
  timed('taxonomy', () => {
    try { require(path.join(ASSETS, 'fsr-coding-taxonomy.cjs')).retrieve(db, prompt, hook.search, 5); }
    catch { /* an index without facet tables falls back, as in the hook */ }
  });
  timed('intent', () => require(path.join(ASSETS, 'fsr-intent.cjs')).evaluate(prompt));
  const hits = hook.search(db, prompt).map(hit => hook.describe(dir, hit));
  timed('rendering', () => hits.length && hook.renderHits(home, 'claude', hits, {}, process.env));
  db.close();
  return times;
}

function profilePhases(home, env, prompts, count) {
  const all = {};
  for (let i = 0; i < count; i++) {
    const start = process.hrtime.bigint();
    spawnSync(process.execPath, ['-e', ''], {env});
    const node = elapsed(start);
    const out = execFileSync(process.execPath, [__filename, '--phase-child', home],
      {input: prompts[i % prompts.length], encoding: 'utf8', env, cwd: ROOT});
    for (const [name, ms] of Object.entries({node_start: node, ...JSON.parse(out)})) {
      (all[name] ??= []).push(ms);
    }
  }
  return Object.fromEntries(Object.entries(all)
    .map(([name, values]) => [name, {n: values.length, ...quantiles(values)}]));
}

function run({home, prompts, n = REFERENCE_SAMPLES, turns = 10, block = 1, blocks = 1,
  timeoutMs = 10000, env: extra = {}, profile = 0, note = null, entry = ENTRY}) {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'fsr-latency-'));
  try {
    fs.cpSync(home, scratch, {recursive: true});
    const env = environment(scratch, extra);
    const meta = describeRun(scratch, prompts, {n, turns, timeoutMs, env: extra, note});
    meta.load_before = os.loadavg();
    // Whether each prompt is answered, and that the index works at all: the hook hides failures.
    const checks = prompts.map((prompt, i) =>
      release.evaluateCase({id: `p${i}`, prompt}, {env, timeoutMs}));
    const preflight = checks.filter(row => row.status !== 'ok')
      .map(row => ({prompt: row.id, error: row.error}));
    const samples = {};
    for (const series of SERIES) {
      samples[series] = plan(series, {n, turns, block, blocks}).map(item => {
        const k = item.i % prompts.length;
        return {...item, ...measure({entry, env, prompt: prompts[k], timeoutMs,
          answers: checks[k].contextBytes > 0, session: `lb-${series}-${item.session}`})};
      });
    }
    meta.load_after = os.loadavg();
    const phases = profile ? profilePhases(scratch, env, prompts, profile) : null;
    return conclude(meta, samples, preflight, phases, []);
  } finally { fs.rmSync(scratch, {recursive: true, force: true}); }
}

// Join the reports of the blocks of one configuration; load and phases stay in the block files.
function merge(reports) {
  const key = ({load_before, load_after, ...meta}) => release.canonical(meta);
  const same = reports.every(report => key(report.meta) === key(reports[0].meta));
  const samples = Object.fromEntries(SERIES.map(name =>
    [name, reports.flatMap(report => report.samples[name]).sort((a, b) => a.i - b.i)]));
  return conclude(reports[0].meta, samples, reports.flatMap(report => report.preflight_errors),
    null, same ? [] : ['different_configuration']);
}

function positive(flag, value) {
  if (!/^\d+$/.test(value) || Number(value) < 1) throw new Error(`${flag} needs a positive number`);
  return Number(value);
}

// `--block i/k`: the i-th of k equal parts of a run.
function parseBlock(flag, value) {
  const [block, blocks] = value.split('/').map(part => positive(flag, part));
  if (!(block <= blocks)) throw new Error('--block is i/k with i <= k');
  return {block, blocks};
}

// `--env K=V`, except the variables that would point the hook away from the copied home.
function parseEnv(value) {
  const at = value.indexOf('=');
  const name = value.slice(0, at);
  if (at < 1 || ['FSR_HOME', 'HOME', 'USERPROFILE'].includes(name)) {
    throw new Error(`--env cannot set ${value}`);
  }
  return {[name]: value.slice(at + 1)};
}

function applyFlag(options, flag, value) {
  if (['--home', '--out', '--cases', '--note'].includes(flag)) options[flag.slice(2)] = value;
  else if (['--n', '--turns', '--profile'].includes(flag)) options[flag.slice(2)] = positive(flag, value);
  else if (flag === '--timeout') options.timeoutMs = positive(flag, value);
  else if (flag === '--block') Object.assign(options, parseBlock(flag, value));
  else if (flag === '--merge') options.merge.push(value);
  else if (flag === '--env') Object.assign(options.env, parseEnv(value));
  else throw new Error(`unknown option ${flag}`);
}

function parseArgs(argv) {
  const options = {n: REFERENCE_SAMPLES, turns: 10, block: 1, blocks: 1, timeoutMs: 10000,
    profile: 0, env: {}, merge: []};
  for (let i = 0; i < argv.length; i += 2) {
    const [flag, value] = [argv[i], argv[i + 1]];
    if (value === undefined) throw new Error(`missing value for ${flag}`);
    applyFlag(options, flag, value);
  }
  if (!options.out) throw new Error('--out is required');
  if (!options.home && !options.merge.length) throw new Error('--home is required');
  return options;
}

const readPrompts = files => files.flatMap(file =>
  JSON.parse(fs.readFileSync(file, 'utf8')).cases.map(item => item.prompt));

// Fail before the measurements, not after them: create the directory and try the file itself.
function prepareOutput(file) {
  // Explicit: Windows may open a directory for appending without an error.
  if (fs.statSync(file, {throwIfNoEntry: false})?.isDirectory()) {
    throw Object.assign(new Error(`EISDIR: --out is a directory: ${file}`), {code: 'EISDIR'});
  }
  fs.mkdirSync(path.dirname(file), {recursive: true});
  const existed = fs.existsSync(file);
  fs.closeSync(fs.openSync(file, 'a'));
  if (!existed) fs.rmSync(file);
}

function main(argv) {
  const options = parseArgs(argv);
  prepareOutput(options.out);
  const report = options.merge.length
    ? merge(options.merge.map(file => JSON.parse(fs.readFileSync(file, 'utf8'))))
    : run({...options, home: path.resolve(options.home),
      prompts: readPrompts(options.cases ? [options.cases] : CASES)});
  fs.writeFileSync(options.out, JSON.stringify(report, null, 1) + '\n');
  const {platform, release: system, arch, cpu, cpus, memory_gb, node, catalog_size, n,
    note} = report.meta;
  console.log(JSON.stringify({machine: {platform, release: system, arch, cpu, cpus, memory_gb,
    node}, catalog_size, n, note}));
  console.log(JSON.stringify({valid: report.valid, reference_run: report.reference_run,
    problems: report.problems, series: report.series, phases: report.phases}));
  return report.valid ? 0 : 1;
}

if (require.main === module) {
  try {
    const argv = process.argv.slice(2);
    if (argv[0] === '--phase-child') {
      console.log(JSON.stringify(phaseChild(argv[1], fs.readFileSync(0, 'utf8'))));
    } else process.exitCode = main(argv);
  } catch (error) {
    console.error(`latency_bench: ${error.message}`);
    process.exitCode = 2;
  }
}
module.exports = {percentile, run, merge, parseArgs, main};
