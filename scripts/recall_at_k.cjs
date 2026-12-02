'use strict';
// Recall ceiling of lexical retrieval: is the expected tool among the top K unfiltered bm25 candidates? (read-only)
// Usage: node scripts/recall_at_k.cjs <cases.json> --split dev|holdout [--trans file.json] [--home H] [--agent claude] [--misses K] [--dump out.json]
// --dump writes {split, rows:[{prompt, trans, expect, pool:[{name, desc, bm25}]}]} (all cases, orig+trad pool, top 20).
// Variants: orig = queryTerms(prompt) + expansions; orig+trad = those + queryTerms(translation of the prompt).
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');
const hook = require('../src/fastskillretrieval/assets/fsr-hook.cjs');

const args = process.argv.slice(2);
const flag = name => { const i = args.indexOf(name); return i >= 0 ? args.splice(i, 2)[1] : undefined; };
const home = flag('--home') || process.env.FSR_HOME || path.join(os.homedir(), '.fsr');
const agent = flag('--agent') || 'claude';
const split = flag('--split');
const transFile = flag('--trans');
const missesK = flag('--misses');
const dumpFile = flag('--dump');
if (!['dev', 'holdout'].includes(split)) { console.error('usage: recall_at_k.cjs <cases.json> --split dev|holdout [--trans f] [--home H] [--misses K]'); process.exit(2); }
const casesFile = args[0];
if (!casesFile) { console.error('missing cases file'); process.exit(2); }
const cases = JSON.parse(fs.readFileSync(casesFile, 'utf8')).cases.filter(c => (c.split || 'dev') === split);
const trans = transFile ? JSON.parse(fs.readFileSync(transFile, 'utf8')) : null;
const db = new DatabaseSync(path.join(home, 'index', agent, 'registry.sqlite3'), { readOnly: true });
const KS = [3, 10, 20, 30];
const MAXK = Math.max(...KS, missesK ? Number(missesK) : 0);

const stmt = db.prepare(
  "SELECT c.name AS name, c.manifest AS manifest, bm25(capability_fts,0,5,4,4,3,2) AS score FROM capability_fts f JOIN capabilities c ON c.id = f.capability_id " +
  "WHERE capability_fts MATCH ? AND c.status = 'enabled' ORDER BY score, c.name LIMIT ?");

function poolRows(terms) {
  const all = [...new Set([...terms, ...[...hook.expansions(terms).values()].flat()])];
  if (!all.length) return [];
  const match = all.map(t => `"${t.replace(/"/g, '""')}"`).join(' OR ');
  return stmt.all(match, MAXK);
}
const pool = terms => poolRows(terms).map(r => r.name);
const descOf = manifest => { try { const m = JSON.parse(manifest); return m.description_original || m.definition?.frontmatter?.description || ''; } catch { return ''; } };

const variants = { orig: c => hook.queryTerms(c.prompt) };
if (trans) variants['orig+trad'] = c => [...new Set([...hook.queryTerms(c.prompt), ...hook.queryTerms(trans[c.prompt] || '')])];

if (dumpFile) {
  const rows = cases.map(c => {
    const t = trans ? (trans[c.prompt] || '') : '';
    const terms = [...new Set([...hook.queryTerms(c.prompt), ...hook.queryTerms(t)])];
    return { prompt: c.prompt, trans: t, expect: c.expect || [],
      pool: poolRows(terms).slice(0, 20).map(r => ({ name: r.name, desc: descOf(r.manifest), bm25: r.score })) };
  });
  fs.writeFileSync(dumpFile, JSON.stringify({ split, rows }, null, 1), 'utf8');
}

const positives = cases.filter(c => c.expect && c.expect.length);
console.log(`split ${split}  positives ${positives.length}`);
for (const [vname, terms] of Object.entries(variants)) {
  const ranked = positives.map(c => ({ c, names: pool(terms(c)) }));
  const cells = KS.map(k => {
    const n = ranked.filter(r => r.names.slice(0, k).some(x => r.c.expect.includes(x))).length;
    return `recall@${k} ${(positives.length ? n / positives.length : 0).toFixed(2)} (${n}/${positives.length})`;
  });
  console.log(`${vname}: ${cells.join('  ')}`);
  if (missesK) {
    const k = Number(missesK);
    for (const r of ranked) {
      if (r.names.slice(0, k).some(x => r.c.expect.includes(x))) continue;
      console.log(`  MISS@${k} ${vname}: ${r.c.prompt}\n    expect: ${r.c.expect.join(', ')}\n    top5: ${r.names.slice(0, 5).join(', ') || '(none)'}`);
    }
  }
}
db.close();
