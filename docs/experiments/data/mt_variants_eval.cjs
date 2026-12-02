'use strict';
const fs = require('node:fs'), path = require('node:path'), { DatabaseSync } = require('node:sqlite');
const [repo, dir] = process.argv.slice(2);
const hook = require(path.join(repo, 'src/fastskillretrieval/assets/fsr-hook.cjs'));
const db = new DatabaseSync(path.join(process.env.FSR_HOME, 'index/claude/registry.sqlite3'), { readOnly: true });
const tr = JSON.parse(fs.readFileSync(path.join(dir, 'trans.json'), 'utf8'));
const sets = { dev: ['scripts/hook_eval_cases_it.json', 'dev'], blind: ['scripts/hook_eval_cases_it_blind.json', 'holdout'] };
const variants = {
  base: p => hook.search(db, p),
  concat: p => hook.search(db, p + ' . ' + tr[p]),
  trans: p => hook.search(db, tr[p]),
  // translation first, original as fallback when translation names nothing
  transElseBase: p => { const h = hook.search(db, tr[p]); return h.length ? h : hook.search(db, p); },
};
for (const [set, [file, split]] of Object.entries(sets)) {
  const cases = JSON.parse(fs.readFileSync(path.join(repo, file), 'utf8')).cases.filter(c => (c.split || 'dev') === split);
  for (const [v, fn] of Object.entries(variants)) {
    let named = 0, r1 = 0, rr = 0, noise = 0, negNamed = 0, pos = 0;
    for (const c of cases) {
      const hits = fn(c.prompt).map(h => h.name), i = hits.findIndex(n => c.expect.includes(n));
      noise += hits.filter(n => !c.expect.includes(n)).length;
      if (c.expect.length) { pos++; if (i >= 0) { named++; rr += 1 / (i + 1); if (!i) r1++; } } else if (hits.length) negNamed++;
    }
    console.log(`${set.padEnd(6)} ${v.padEnd(14)} named ${named}/${pos}  R@1 ${r1}  MRR ${(rr / pos).toFixed(3)}  noise ${noise}  negNamed ${negNamed}/${cases.length - pos}`);
  }
}
