'use strict';

const fs = require('node:fs');
const path = require('node:path');
const {performance} = require('node:perf_hooks');

const phase = path.dirname(__dirname);
const root = path.resolve(phase, '../..');
const home = path.join(phase, '00_baseline/fsr');
const before = require(path.join(phase, '00_baseline/hook-da4f895.cjs'));
const after = require(path.join(root, 'src/fastskillretrieval/assets/fsr-hook.cjs'));
const sources = JSON.parse(fs.readFileSync(path.join(home, 'index/claude/sources.json')));
const display = new Map(Object.values(sources).map(entry => [entry.name, entry.kind]));
const labelsFor = c => new Set(c.expect.map(n => sources[n]?.name || n));
const sets = {
  dev: JSON.parse(fs.readFileSync(path.join(root, 'scripts/hook_eval_cases_it.json'))).cases.filter(c=>c.split==='dev'),
  it: JSON.parse(fs.readFileSync(path.join(root, 'scripts/hook_eval_cases_it.json'))).cases.filter(c=>c.split==='holdout'),
  replay: JSON.parse(fs.readFileSync(path.join(root, 'scripts/hook_eval_cases_it_blind.json'))).cases,
  mixed: JSON.parse(fs.readFileSync(path.join(root, 'scripts/hook_eval_cases.json'))).cases,
};
if (process.argv[2] === 'confirm') {
  for (const lang of ['it','en']) {
    sets['confirm-'+lang] = JSON.parse(fs.readFileSync(path.join(phase, '02_confirm/cases.json'))).cases.filter(c=>c.language===lang);
  }
}

const results = {};
for (const [set, cases] of Object.entries(sets)) {
  let unchanged = 0;
  const resultsForSet = { baseline: [], fix: [] };
  for (const c of cases) {
    const [old, current] = [before,after].map((h, i) => {
      const start = performance.now();
      const ctx = h.run({prompt:c.prompt}, 'claude', {FSR_HOME:home, FSR_UI:'off'})?.hookSpecificOutput?.additionalContext || '';
      const ms = performance.now()-start;
      const bodies = [...ctx.matchAll(/^--- (?:skill|command) (\S+) \(files in /gm)].map(m=>m[1]).filter(n=>display.has(n));
      return {ctx, ms, bodies, expect: labelsFor(c), bytes: Buffer.byteLength(ctx)};
    });
    if (old.ctx.split('\n')[0] === current.ctx.split('\n')[0]) unchanged++;
    resultsForSet.baseline.push(old);
    resultsForSet.fix.push(current);
  }
  results[set] = {unchanged, count:cases.length};
  for (const [name, rows] of Object.entries(resultsForSet)) {
    const times = rows.map(r=>r.ms).sort((a,b)=>a-b);
    results[set][name] = {
      expectedBody: rows.filter(r=>r.bodies.some(n=>r.expect.has(n))).length,
      unexpectedBodies: rows.flatMap(r=>r.bodies.filter(n=>!r.expect.has(n))).length,
      negativeBody: rows.filter(r=>!r.expect.size && r.bodies.length).length,
      contextBytes: rows.reduce((sum,r)=>sum+r.bytes,0),
      p95PlatformMs: +times[Math.ceil(times.length*0.95)-1].toFixed(3),
    };
  }
}
console.log(JSON.stringify(results, null, 2));
