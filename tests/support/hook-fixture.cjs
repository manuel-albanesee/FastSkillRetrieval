'use strict';

// Shared fixtures for the direct hook tests: a throwaway FSR_HOME with a small SQLite index.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {createHash} = require('node:crypto');
const {DatabaseSync} = require('node:sqlite');

const ASSETS = path.join(__dirname, '..', '..', 'src', 'fastskillretrieval', 'assets');
const PROMPT = 'review kubernetes ingress manifest staging cluster';
const TEXT = 'review kubernetes ingress manifest staging cluster';

const cleanups = new WeakMap();

// One hook per test, last registered first: Windows cannot delete a folder with an open database.
function defer(t, cleanup) {
  let stack = cleanups.get(t);
  if (!stack) {
    cleanups.set(t, stack = []);
    t.after(() => { while (stack.length) stack.pop()(); });
  }
  stack.push(cleanup);
}

function tempHome(t) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'fsr-hook-'));
  defer(t, () => fs.rmSync(home, {recursive: true, force: true}));
  return home;
}

// Writes to an index file and always closes it, also when the work throws.
function withDb(file, work) {
  const db = new DatabaseSync(file);
  try { return work(db); } finally { db.close(); }
}

// rows: {name, kind?, status?, text?}. Filler rows give bm25 enough corpus for strong scores.
function buildIndex(home, rows) {
  const dir = path.join(home, 'index', 'claude');
  fs.mkdirSync(dir, {recursive: true});
  const sources = {};
  withDb(path.join(dir, 'registry.sqlite3'), db => {
    db.exec('CREATE TABLE capabilities(id TEXT PRIMARY KEY,name TEXT,kind TEXT,status TEXT);'
      + 'CREATE VIRTUAL TABLE capability_fts USING fts5('
      + 'capability_id UNINDEXED,description,capabilities,use_when,aliases,technologies);');
    const cap = db.prepare('INSERT INTO capabilities VALUES(?,?,?,?)');
    const fts = db.prepare('INSERT INTO capability_fts VALUES(?,?,?,?,?,?)');
    db.exec('BEGIN');
    for (let i = 0; i < 300; i++) {
      cap.run(`f${i}`, `filler${i}`, 'skill', 'enabled');
      fts.run(`f${i}`, `unrelated topic number${i}`, '', '', '', '');
    }
    for (const {name, kind = 'skill', status = 'enabled', text = TEXT} of rows) {
      cap.run(name, name, kind, status);
      fts.run(name, text, '', '', '', '');
      sources[name] = {kind, name: name.replace(/^(?:agent|cmd)--/, '')};
    }
    db.exec('COMMIT');
  });
  fs.writeFileSync(path.join(dir, 'sources.json'), JSON.stringify(sources));
  return path.join(dir, 'registry.sqlite3');
}

function openIndex(t, file) {
  const db = new DatabaseSync(file);
  defer(t, () => db.close());
  return db;
}

function writeSkill(home, staged, body, frontmatter = 'description: x') {
  const dir = path.join(home, 'sources', 'claude', staged);
  fs.mkdirSync(dir, {recursive: true});
  fs.writeFileSync(path.join(dir, 'SKILL.md'), `---\n${frontmatter}\n---\n${body}`);
}

// facets: [facet, concept, name, kind, evidence]. digest defaults to the current vocabulary.
function addFacets(file, facets, digest) {
  const current = createHash('sha256')
    .update(fs.readFileSync(path.join(ASSETS, 'fsr-coding-vocabulary.json'))).digest('hex');
  withDb(file, db => {
    db.exec('CREATE TABLE fsr_coding_vocabulary (digest TEXT NOT NULL);'
      + 'CREATE TABLE fsr_coding_facets (facet TEXT NOT NULL, concept TEXT NOT NULL, name TEXT NOT NULL,'
      + ' kind TEXT NOT NULL, evidence TEXT NOT NULL, PRIMARY KEY (facet, concept, name)) WITHOUT ROWID');
    db.prepare('INSERT INTO fsr_coding_vocabulary VALUES (?)').run(digest ?? current);
    const insert = db.prepare('INSERT INTO fsr_coding_facets VALUES (?,?,?,?,?)');
    for (const row of facets) insert.run(...row);
  });
}

// The type table written by init_index; kinds come from the sources.json written by buildIndex.
function addTypes(file, override = {}) {
  const sources = JSON.parse(fs.readFileSync(path.join(path.dirname(file), 'sources.json'), 'utf8'));
  withDb(file, db => {
    db.exec('CREATE TABLE fsr_resource_types (name TEXT PRIMARY KEY, display TEXT NOT NULL,'
      + ' kind TEXT NOT NULL, origin TEXT NOT NULL) WITHOUT ROWID');
    const insert = db.prepare('INSERT INTO fsr_resource_types VALUES (?,?,?,?)');
    for (const [name, entry] of Object.entries(sources)) {
      insert.run(name, entry.name, override[name] ?? entry.kind, 'user');
    }
  });
}

module.exports = {ASSETS, PROMPT, tempHome, buildIndex, withDb, openIndex, writeSkill, addFacets, addTypes};
