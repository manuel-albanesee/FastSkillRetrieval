'use strict';
// Dumps catalog + per-case FTS rankings (hook hits and unfiltered bm25 top-N) for the e5+RRF prototype.
// Usage: node e5_rrf_dump.cjs <repo> <cases.json> <split> <out.json>
// Only the dev split is allowed: any other split exits with code 2 before the index is opened.
const [repo, casesFile, split, out] = process.argv.slice(2);
if (split !== 'dev') { console.error(`refusing split "${split}": only dev is allowed`); process.exit(2); }
const path = require('node:path');
const os = require('node:os');
const fs = require('node:fs');
const { DatabaseSync } = require('node:sqlite');
const hook = require(path.join(repo, 'src/fastskillretrieval/assets/fsr-hook.cjs'));
// Same index as scripts/hook_eval.cjs: FSR_HOME, else ~/.fsr.
const home = process.env.FSR_HOME || path.join(os.homedir(), '.fsr');
const db = new DatabaseSync(path.join(home, 'index', 'claude', 'registry.sqlite3'), { readOnly: true });
const WEIGHTS = '0,5,4,4,3,2'; // same as fsr-hook.cjs
const quoted = t => `"${t.replace(/"/g, '""')}"`;

const catalog = db.prepare("SELECT id, name, kind, manifest FROM capabilities WHERE status = 'enabled' ORDER BY name").all()
  .map(r => { const m = JSON.parse(r.manifest); return { id: r.id, name: r.name, kind: r.kind,
    desc: m.description_original || m.definition?.frontmatter?.description || '' }; });

const cases = JSON.parse(fs.readFileSync(casesFile, 'utf8')).cases.filter(c => (c.split || 'dev') === split);
const rows = cases.map(c => {
  const hits = hook.search(db, c.prompt).map(h => h.name);
  const terms = hook.queryTerms(c.prompt);
  const expanded = [...hook.expansions(terms).values()].flat();
  const all = terms.concat(expanded);
  let fts = [];
  if (all.length) {
    fts = db.prepare(`SELECT c.name AS name, bm25(capability_fts,${WEIGHTS}) AS score FROM capability_fts f
      JOIN capabilities c ON c.id = f.capability_id WHERE capability_fts MATCH ? AND c.status = 'enabled'
      ORDER BY score, c.name LIMIT 30`).all(all.map(quoted).join(' OR ')).map(r => ({ name: r.name, score: r.score }));
  }
  return { prompt: c.prompt, expect: c.expect || [], hits, fts, nterms: terms.length };
});
fs.writeFileSync(out, JSON.stringify({ split, catalog, rows }, null, 1));
console.log(`catalog ${catalog.length} (empty desc ${catalog.filter(c => !c.desc).length}), cases ${rows.length}`);
