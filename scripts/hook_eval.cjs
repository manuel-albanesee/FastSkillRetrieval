'use strict';
// Measures the prompt hook's retrieval on labelled prompts against a real FSR index (read-only).
// Usage: node scripts/hook_eval.cjs [cases.json] [--home <FSR_HOME>] [--agent claude] [--split dev|holdout|all] [--ablate] [--verbose]
// For each strong-coverage threshold it reports:
//   named   positive cases whose expected tool is among the named hits (threshold-independent)
//   body    positive cases whose expected skill or command qualifies for body injection (strong, in the first 2 hits)
//   waste   bodies that qualify but are not expected (every qualifying body for a negative case counts)
// It also prints recall@1, recall@3 and MRR over the positive cases (rank of the first expected name among the hits).
// --split picks the cases by their `split` field (a case without one is dev). --ablate removes each EXPAND key in turn,
// at the default thresholds, and prints the keys that change at least one metric (sorted by dWaste, then key).
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');
const hook = require('../src/fastskillretrieval/assets/fsr-hook.cjs');

const args = process.argv.slice(2);
const flag = name => { const i = args.indexOf(name); return i >= 0 ? args.splice(i, 2)[1] : undefined; };
const bool = name => { const i = args.indexOf(name); if (i < 0) return false; args.splice(i, 1); return true; };
const verbose = bool('--verbose');
const ablate = bool('--ablate');
const home = flag('--home') || process.env.FSR_HOME || path.join(os.homedir(), '.fsr');
const agent = flag('--agent') || 'claude';
const split = flag('--split') || 'all';
if (!['dev', 'holdout', 'all'].includes(split)) { console.error(`invalid --split ${split} (dev|holdout|all)`); process.exit(2); }
const casesFile = args[0] || path.join(__dirname, 'hook_eval_cases.json');
const allCases = JSON.parse(fs.readFileSync(casesFile, 'utf8')).cases;
const cases = split === 'all' ? allCases : allCases.filter(c => (c.split || 'dev') === split);
const index = path.join(home, 'index', agent);
const db = new DatabaseSync(path.join(index, 'registry.sqlite3'), { readOnly: true });
let sources = {};
try { sources = JSON.parse(fs.readFileSync(path.join(index, 'sources.json'), 'utf8')) || {}; } catch { /* use registry kinds */ }

const rankOf = r => { const i = r.hits.findIndex(h => r.expect.includes(h.name)); return i < 0 ? 0 : i + 1; };

// Metrics at one threshold setting (env for hook.strong; {} = defaults).
function measure(runs, env = {}) {
  const positives = runs.filter(r => r.expect.length);
  let body = 0, waste = 0, negatives = 0, noise = 0, negNamed = 0, rr = 0;
  const named = positives.filter(r => rankOf(r) > 0).length;
  for (const r of runs) {
    const injected = r.hits.slice(0, 2).filter(h => {
      const kind = sources[h.name]?.kind ?? h.kind;
      return (kind === 'skill' || kind === 'command') && hook.strong(h, env);
    });
    if (r.expect.length && injected.some(h => r.expect.includes(h.name))) body++;
    const wasted = injected.filter(h => !r.expect.includes(h.name)).length;
    waste += wasted;
    if (!r.expect.length && wasted) negatives++;
    // Named noise counts every unexpected hit, agents included (their name and description reach the context).
    const unexpected = r.hits.filter(h => !r.expect.includes(h.name)).length;
    noise += unexpected;
    if (!r.expect.length && unexpected) negNamed++;
    if (r.expect.length && rankOf(r)) rr += 1 / rankOf(r);
  }
  return { named, body, waste, negatives, noise, negNamed, mrr: positives.length ? rr / positives.length : 0 };
}

const runWith = opts => cases.map(c => ({ ...c, hits: hook.search(db, c.prompt, opts) }));
const runs = runWith({});
const positives = runs.filter(r => r.expect.length);

if (ablate) {
  const base = measure(runs);
  const signed = (n, digits = 0) => (n > 0 ? '+' : '') + n.toFixed(digits);
  const rows = [];
  for (const key of hook.EXPAND.keys()) {
    const table = new Map([...hook.EXPAND].filter(([k]) => k !== key));
    const m = measure(runWith({ expand: table }));
    const d = { named: m.named - base.named, body: m.body - base.body, waste: m.waste - base.waste,
      neg: m.negatives - base.negatives, noise: m.noise - base.noise, negNamed: m.negNamed - base.negNamed, mrr: m.mrr - base.mrr };
    if (d.named || d.body || d.waste || d.neg || d.noise || d.negNamed || Math.abs(d.mrr) > 1e-9) rows.push({ key, ...d });
  }
  rows.sort((a, b) => a.waste - b.waste || a.noise - b.noise || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
  console.log(`cases ${runs.length} (positive ${positives.length}, split ${split})`);
  console.log(`baseline named ${base.named} body ${base.body} waste ${base.waste} negatives-hit ${base.negatives} noise ${base.noise} negatives-named ${base.negNamed} MRR ${base.mrr.toFixed(2)}`);
  console.log('key  dNamed  dBody  dWaste  dNeg  dNoise  dNegNamed  dMRR');
  for (const r of rows) {
    console.log(`${r.key}  ${signed(r.named)}  ${signed(r.body)}  ${signed(r.waste)}  ${signed(r.neg)}  ${signed(r.noise)}  ${signed(r.negNamed)}  ${signed(r.mrr, 2)}`);
  }
  db.close();
  process.exit(0);
}

if (verbose) {
  for (const r of runs) {
    console.log(`\n${r.expect.length ? '+' : '-'} ${r.prompt.slice(0, 90)}`);
    for (const h of r.hits) {
      const mark = r.expect.includes(h.name) ? 'ok ' : '   ';
      console.log(`  ${mark}${h.score.toFixed(1).padStart(6)}  ${String(h.matched).padStart(2)}/${h.terms}  ${h.name}`);
    }
  }
  console.log('');
}
const first = positives.filter(r => rankOf(r) === 1).length;
const top3 = positives.filter(r => rankOf(r) > 0 && rankOf(r) <= 3).length;
const { named, mrr, noise, negNamed } = measure(runs);
const ratio = n => (positives.length ? n / positives.length : 0).toFixed(2);
console.log(`cases ${runs.length} (positive ${positives.length}, split ${split})  named ${named}/${positives.length}`);
console.log(`recall@1 ${ratio(first)}  recall@3 ${ratio(top3)}  MRR ${mrr.toFixed(2)}`);
console.log(`noise ${noise}  negatives-named ${negNamed}`);
console.log('cap  coverage  body  waste  negatives-hit');
for (const cap of [8, 10, 12, 15, 64]) {
  for (const coverage of [0.2, 0.25, 0.3, 0.35, 0.4, 0.5]) {
    const m = measure(runs, { FSR_STRONG_COVERAGE: String(coverage), FSR_STRONG_CAP: String(cap) });
    const mark = cap === hook.STRONG.cap && coverage === hook.STRONG.coverage ? '   <- default' : '';
    console.log(`${String(cap).padStart(3)}  ${coverage.toFixed(2).padStart(8)}  ${String(m.body).padStart(4)}`
      + `  ${String(m.waste).padStart(5)}  ${String(m.negatives).padStart(13)}${mark}`);
  }
}
db.close();
