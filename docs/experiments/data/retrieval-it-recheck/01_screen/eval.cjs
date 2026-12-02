'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');
const { performance } = require('node:perf_hooks');

const root = path.resolve(__dirname, '../../..');
const phases = path.dirname(__dirname);
const baseline = path.join(phases, '00_baseline');
const headHookPath = process.env.FSR_EXPERIMENT_HOOK || path.join(baseline, 'hook-da4f895.cjs');
const hook = require(headHookPath);
const open = (home) => new DatabaseSync(path.join(home, 'index/claude/registry.sqlite3'), { readOnly: true });
const catalog = process.env.FSR_EXPERIMENT_CATALOG || 'fsr';
const db = open(path.join(baseline, catalog));
const total = db.prepare('SELECT COUNT(*) AS n FROM capability_fts').get().n;
const names = new Set(db.prepare("SELECT name FROM capabilities WHERE status = 'enabled'").all().map(r => r.name));
const query = db.prepare(`
  SELECT c.name, c.kind, -bm25(capability_fts,0,5,4,4,3,2) AS score
  FROM capability_fts f JOIN capabilities c ON c.id = f.capability_id
  WHERE capability_fts MATCH ? AND c.status = 'enabled'
`);
const translations = read(path.join(root, 'docs/experiments/data/it_en_translations.json'));

function read(file) { return JSON.parse(fs.readFileSync(file, 'utf8')); }

function concepts(dbQuery, prompt, settings) {
  const terms = hook.queryTerms(prompt);
  if (terms.length < 2) return [];
  const expanded = hook.expansions(terms);
  const hits = new Map();
  for (const word of terms) {
    const best = new Map();
    for (const term of [word, ...(expanded.get(word) || [])]) {
      const rows = dbQuery.all(`"${term}"`);
      const original = term === word;
      if (!original && settings.maxDf && rows.length > settings.maxDf * total) continue;
      for (const {name, kind, score} of rows) {
        const nameTerms = hook.queryTerms(name.replace(/^(agent|cmd)--/, ''));
        const inName = nameTerms.includes(term);
        const weight = original ? 1 : settings.weight ?? 0.7;
        const value = weight * score * (inName ? 1 + (settings.name ?? 0) : 1);
        if (!best.has(name) || best.get(name).value < value) best.set(name, {name, kind, value});
      }
    }
    for (const {name, kind, value} of best.values()) {
      const hit = hits.get(name) || {name, kind, score: 0, matched: 0};
      hit.score += value;
      hit.matched += Number(value >= 0.5);
      hits.set(name, hit);
    }
  }
  const ranked = [...hits.values()].filter(h => h.score >= (settings.threshold ?? 12) && h.matched >= (settings.min ?? 1))
    .sort((a, b) => b.score - a.score || (a.name < b.name ? -1 : 1));
  const take = (rows, max) => rows.filter(h => h.score >= rows[0].score * (settings.relative ?? 0.6)).slice(0, max);
  const selected = take(ranked, settings.limit ?? 3);
  if (settings.slots !== 0) {
    const agents = ranked.filter(h => h.kind === 'agent');
    const slots = (settings.slots ?? 2) - selected.filter(h => h.kind === 'agent').length;
    selected.push(...take(agents.filter(h => !selected.includes(h)), Math.max(0, slots)));
  }
  return selected;
}

const italianMarkers = new Set('abbiamo anche che ci cosa del della delle degli di dopo dove fai gli il la le mi nel nella nelle nello non ogni per prima quale quali senza serve si sul sulla tra una un'.split(' '));
function italianPrompt(prompt) {
  const signals = new Set((prompt.toLowerCase().match(/[\p{L}]+/gu) || []).filter(
    word => italianMarkers.has(word) || /[àèéìòù]/.test(word)
  ));
  return signals.size >= 2;
}

function series() {
  const main = require(path.join(baseline, 'hook-02d62bd.cjs'));
  const base = {
    main: p => main.search(db, p),
    head: p => hook.search(db, p),
  };
  const variants = {
    'head-df05': p => hook.search(db, p, {maxDf: 0.05}),
    'head-df10': p => hook.search(db, p, {maxDf: 0.10}),
    'head-df20': p => hook.search(db, p, {maxDf: 0.20}),
    translation: p => hook.search(db, translations[p] || p),
    concat: p => hook.search(db, translations[p] ? p + ' ' + translations[p] : p),
    'head-min2': p => hook.search(db, p).filter(h => h.matched >= 2),
    'head-top3': p => hook.search(db, p).slice(0, 3),
  };
  const dismax = {
    'dismax': {},
    'dismax-name': {name: 0.6},
    'dismax-name-df10': {name: 0.6, maxDf: 0.10},
    'dismax-name-w1': {name: 0.6, weight: 1},
    'dismax-name-min2': {name: 0.6, min: 2},
    'dismax-name-min2-noslots': {name: 0.6, min: 2, slots: 0},
    'dismax-name-min2-slot1': {name: 0.6, min: 2, slots: 1},
    'dismax-name-min2-t10': {name: 0.6, min: 2, threshold: 10},
    'dismax-name-min2-t14': {name: 0.6, min: 2, threshold: 14},
    'dismax-name-min2-t16': {name: 0.6, min: 2, threshold: 16},
    'dismax-name-min2-r75': {name: 0.6, min: 2, relative: 0.75},
  };
  for (const [id, opts] of Object.entries(dismax)) variants[id] = p => concepts(query, p, opts);
  variants['head-trim'] = p => hook.search(db, p).filter((h, i) => i === 0 || h.matched >= 2);
  variants['head-fallback'] = p => {
    const hits = hook.search(db, p);
    return hits.length ? hits : concepts(query, p, {name: 0.6, min: 2, threshold: 14}).slice(0, 1);
  };
  variants['trim-fallback'] = p => {
    const hits = variants['head-trim'](p);
    return hits.length ? hits : concepts(query, p, {name: 0.6, min: 2, threshold: 14}).slice(0, 1);
  };
  variants['agreement'] = p => {
    const hits = hook.search(db, p);
    if (!hits.length) return [];
    const fallback = concepts(query, p, {name: 0.6, min: 2, threshold: 14});
    if (!fallback.length) return hits;
    const strong = new Set(fallback.map(h => h.name));
    return hits.filter((h, i) => i === 0 || h.matched >= 2 || strong.has(h.name));
  };
  variants['union-trim'] = p => {
    const hits = variants['head-trim'](p);
    const rescue = concepts(query, p, {name: 0.6, min: 2, threshold: 14})[0];
    if (!rescue || hits.some(h => h.name === rescue.name)) return hits;
    return [...hits, rescue].slice(0, 3);
  };
  variants['dismax-name-min2-w1'] = p => concepts(query, p, {name: 0.6, min: 2, weight: 1});
  variants['it-dismax'] = p => italianPrompt(p) ? variants['dismax-name-min2-w1'](p) : base.head(p);
  variants['it-df05'] = p => italianPrompt(p) ? variants['head-df05'](p) : base.head(p);
  const reviewedHome = path.join(phases, '01_screen/reviewed');
  if (catalog === 'fsr' && fs.existsSync(path.join(reviewedHome, 'index/claude/registry.sqlite3'))) {
    const reviewed = open(reviewedHome);
    variants.reviewed = p => hook.search(reviewed, p);
  }
  return {...base, ...variants};
}

function rows(rel) { return read(path.join(root, rel)).cases; }
function measure(run, cases) {
  const output = [];
  const t = [];
  for (const c of cases) {
    const start = performance.now();
    const hits = run(c.prompt);
    t.push(performance.now() - start);
    output.push({ prompt: c.prompt, expect: c.expect, hits: hits.map(h => h.name) });
  }
  const hasLabel = output.filter(r => r.expect.length);
  const ranks = hasLabel.map(r => r.hits.findIndex(n => r.expect.includes(n)) + 1);
  const times = t.sort((a,b) => a-b);
  const metrics = {
    positives: hasLabel.length,
    missingLabels: hasLabel.filter(r => !r.expect.some(n => names.has(n))).length,
    named: ranks.filter(r => r > 0).length,
    r1: ranks.filter(r => r === 1).length,
    r3: ranks.filter(r => r > 0 && r <= 3).length,
    mrr: +(ranks.reduce((sum, r) => sum + (r ? 1/r : 0), 0) / ranks.length).toFixed(4),
    noise: output.reduce((sum, r) => sum + r.hits.filter(n => !r.expect.includes(n)).length, 0),
    negatives: output.length - hasLabel.length,
    negNamed: output.filter(r => !r.expect.length && r.hits.length).length,
    p95: +times[Math.ceil(times.length * 0.95)-1].toFixed(3),
  };
  return {metrics, output};
}

const [mode, ...ids] = process.argv.slice(2);
const it = rows('scripts/hook_eval_cases_it.json');
const cases = mode.startsWith('confirm')
  ? Object.fromEntries(['it','en'].map(lang => [lang, read(path.join(phases, mode === 'confirm2' ? '02_confirm/cases2.json' : '02_confirm/cases.json')).cases.filter(c => c.language === lang)]))
  : {
      dev: it.filter(c => c.split === 'dev'),
      it: it.filter(c => c.split === 'holdout'),
      replay: rows('scripts/hook_eval_cases_it_blind.json'),
      enLegacy: rows('scripts/hook_eval_cases.json'),
    };
const all = series();
const report = {};
for (const id of ids.length ? ids : Object.keys(all)) {
  if (!(id in all)) throw new Error(`Unknown variant: ${id}`);
  report[id] = {};
  for (const [name, dataset] of Object.entries(cases)) {
    report[id][name] = measure(all[id], dataset);
    console.log(id.padEnd(25), name.padEnd(10), JSON.stringify(report[id][name].metrics));
  }
}
const files = {
  confirm: '02_confirm/results.json',
  confirm2: '02_confirm/results2.json',
  extend: '01_screen/extensions.json',
  screen: '01_screen/results.json',
};
const out = files[mode];
const resultPath = catalog === 'fsr' ? out : out.replace(/\.json$/, '-extended.json');
fs.writeFileSync(path.join(phases, resultPath), JSON.stringify(report, null, 2) + '\n');
db.close();
