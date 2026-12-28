'use strict';
// FastSkillRetrieval prompt hook (Claude Code `UserPromptSubmit`, Codex `UserPromptSubmit`).
// Queries <FSR_HOME>/index/<agent>/registry.sqlite3 read-only with node:sqlite (Node 22.16+ in 22.x, or 24+).
// Besides names, injects the SKILL.md text of the top hits from <FSR_HOME>/sources/<agent>/, once per session
// (the only state it writes: <FSR_HOME>/sessions/<session_id>.json).
// Usage: node fsr-hook.cjs <agent>
// Env:   FSR_HOME (default ~/.fsr)   FSR_MODE = inject (default) | suggest (log only) | off
//        FSR_INJECT_BODY = on (default) | off   FSR_BODY_HITS (default 2)   FSR_BODY_LIMIT bytes per skill (default 8000)
//        FSR_INJECT_LIMIT total bytes of injected context (default 12000, min 1000)
//        FSR_STRONG_COVERAGE share of request terms a hit must match for its text to be injected (default 0.3)
//        FSR_STRONG_CAP max request terms counted for that share (default 12)
//        FSR_EXPAND_MAX_DF fraction 0-1: drop expanded (translated) terms found in more than that share of indexed rows
//          (default 0.05, but a term found in up to 20 rows always stays; 0 = off)
//        FSR_EXPAND = base restores the previous expansion (no default frequency limit)
//        FSR_INTENT_MODE = enforce (default) | shadow | off (Claude Code)
//        FSR_DISTILLED_INDEX = 1 opts in to the project-local index (Claude Code)
//        FSR_CODING_TAXONOMY = 1 (default) scopes lexical retrieval; 0 disables it; all also scopes compound retrieval
//        FSR_CODING_FALLBACK = names (default), apply (allow bodies), shadow (forecast apply), or off
//        FSR_TYPE_MODE = apply (default) | shadow (capture records the difference only) | off (selection of 0.4.2)
//          when the request asks for one resource type, put a supported resource of that type first
//        FSR_CLAUSE_MODE = apply (default) | shadow (capture records the difference only) | off
//          one resource per action when the request has two
//        FSR_DIRECTORY_MODE = off (default) | shadow (capture records the difference only) | apply (Claude Code)
//          reorder the selection by the evidence of the folder catalog (table fsr_directory_facets)
//        FSR_DIRECTORY_EXTEND = 1 laboratory only: also add up to five resources of the request's catalog branch
//        FSR_LEARNING_MODE = off (default) | collect | auto | manual: local learning data (Claude Code)
//        FSR_LEARNING_DAYS days a collected case is kept (default 30, 0 = no expiry)
//        FSR_CANDIDATE_MODE = shadow records hypothetical delivery in local learning cases (Claude Code)
//        FSR_UI = on (default) | off   user-facing banner (SessionStart) and per-prompt notices (systemMessage)
//        FSR_GATE_WAIT ms (default 2000)   FSR_GATE_LEASE ms (default 60000)
// Any problem results in no output: the hook never blocks the prompt.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const STOP = new Set(`a ad agli al all alla alle allo anche che chi col come con da dai dal dall dalla dalle
dallo dei del dell della delle dello di due e è ed fra gia già gli ha hanno ho i il in l la
le lo ma mi ne nei nel nell nella nelle nello non o per perche perché piu più quale quali
quest se si sia sono su sui sul sull sulla sulle sullo ti tra un una uno cosi così
the of to and for with an is are was were be been on at by from in as or its this that
these those into about my your our their please can you i me it do does how what
did show add undo last file files
continue next step steps three lines explain again choose approach just`.split(/\s+/));
const ELISION = /\b(?:c|l|d|dov|cos|com|quell|quest|dell|all|dall|nell|sull|un|anch)['’](?=[\p{L}\p{N}_])/gu;
const WEIGHTS = '0,5,4,4,3,2'; // capability_id, description, capabilities, use_when, aliases, technologies
const LIMITS = { threshold: -12, relative: 0.6, limit: 3, minTerms: 2 };
// A hit is "strong" (its full text may be injected) only when it matches at least `minMatched` distinct request
// terms covering `coverage` of them, counted against at most `cap` terms so long requests are not penalised.
// Weaker hits are still named: a false positive then costs a few tokens instead of a whole SKILL.md.
// Tuned with scripts/hook_eval.cjs (best body recall with no injection on the negative prompts).
const STRONG = { minMatched: 2, coverage: 0.3, cap: 12 };

function queryTerms(text) {
  let v = String(text).normalize('NFC').toLowerCase().replace(ELISION, ' ');
  v = v.replace(/\bc\+\+/g, ' cpp ').replace(/\bc#/g, ' csharp ');
  const seen = new Set();
  // Bare numbers ("7.3k tokens", "85 agents") match version strings in unrelated skills.
  for (const t of v.match(/[\p{L}\p{N}]+/gu) || []) if (!STOP.has(t) && !/^\p{N}+$/u.test(t)) seen.add(t);
  return [...seen].slice(0, 64);
}

// Italian request words -> English index terms (the indexed descriptions are mostly English; FTS5 has no stemming
// or translation). A key ending in '*' is a prefix, otherwise an exact word. Deterministic, no model involved.
const EXPAND = new Map(Object.entries({
  'semplific*': 'simplify simplifier simplification', 'semplice': 'simple simplify', 'complicat*': 'complex complicated',
  'progetta progettare progettazione progettiamo progettato': 'design architect','architettur*': 'architecture design architect',
  'rete reti': 'network connectivity', 'connettivit*': 'connectivity network troubleshoot',
  'diagnos* diagnostic*': 'diagnose troubleshoot diagnostic', 'libreria librerie': 'library libraries docs',
  'lent*': 'slow performance', 'prestazion*': 'performance slow optimize', 'bottiglia': 'bottleneck performance',
  'colli': 'bottleneck', 'compil*': 'build compile compilation', 'errore errori': 'error errors fix',
  'pulisc* pulizi*': 'clean cleanup', 'mort* inutilizz*': 'dead unused cleanup',
  'spieg*': 'explain understand', 'esistent*': 'existing codebase', 'esplor*': 'explore codebase',
  'memoria': 'memory', 'caricament*': 'loading load',
  'sicurezza': 'security vulnerability', 'vulnerabil*': 'vulnerability security', 'segret*': 'secret secrets security',
  'revision*': 'review', 'rivedi rivedere': 'review', 'controll*': 'review check',
  'ottimizz*': 'optimize optimization performance', 'ricerca': 'search find', 'cerc*': 'search find',
  'trov* trovare': 'find search', 'flusso flussi': 'flow trace', 'traccia': 'trace flow',
  'sessione sessioni': 'session sessions', 'dipendenz*': 'dependencies dependency', 'documentazion*': 'documentation docs',
  'pianific*': 'plan planning', 'piani': 'plan planning', 'ristruttur*': 'refactor refactoring',
  'implement*': 'implement implementation', 'aggiorn*': 'update updated latest', 'codice': 'code',
  'comportament*': 'behavior behaviour', 'notific*': 'notification notifications', 'servizio servizi': 'service services',
  'sito': 'website web', 'progetto': 'project', 'guidat*': 'driven tdd', 'sviluppo': 'development develop',
  'correggi correggere': 'fix correct', 'fallisce fallire': 'fail failing failure',
  'esempio esempi': 'example examples', 'sicuro': 'secure safe',
  'dati': 'data', 'distribuzion*': 'deploy deployment', 'rilascio': 'release deploy',
  'coda': 'queue queues', 'tentativ* ripetut* riprov*': 'retry retries', 'idempotenz*': 'idempotency idempotent',
  'ridisegn*': 're render rendering', 'integrazion*': 'ci cd integration', 'continua': 'continuous',
  'test': 'tests testing', 'pytest': 'python testing', 'modulo': 'module',
  'risolv*': 'resolve resolver fix', 'revisore revisori': 'reviewer review',
  'automatizz* automazion*': 'automation automate', 'monitoragg*': 'monitoring monitor',
  'architetto architetti': 'architect', 'pianificatore': 'planner plan', 'verific*': 'verify verification check',
  'ciclo cicli': 'loop cycle', 'convenzional*': 'conventional',
  'debugg*': 'debugging', 'lint*': 'linting',
}).flatMap(([keys, en]) => keys.split(' ').map(k => [k, en.split(' ')])));
// English technical verbs conjugated the Italian way (deploya, committare, debugga, mergia): word = base
// [+ doubled last consonant] [+ i, only after g/c] + suffix, base being the root without its final 'e'.
const ANGLO_ROOTS = ('deploy merge commit push pull debug refactor fix lint build test check log cache split patch rebase '
  + 'stash scrape parse mock profile format benchmark trigger track scale monitor fetch install configure squash crash '
  + 'hook script').split(' ');
const ANGLO_SUFFIXES = 'a o i e are ato ata ati ate ando iamo ano alo ala ali ale arlo arla arli azione azioni'.split(' ');
const ANGLO_EXCLUDED = new Set('logo loghi testa teste testi scala scali loggia logge'.split(' '));
function anglicisms(word) {
  if (ANGLO_EXCLUDED.has(word)) return [];
  const found = [];
  for (const r of ANGLO_ROOTS) {
    if (word === r) continue;
    const base = r.endsWith('e') ? r.slice(0, -1) : r;
    if (!word.startsWith(base)) continue;
    const last = base[base.length - 1];
    const rest = word.slice(base.length);
    const tails = [rest];
    if (rest.startsWith(last)) tails.push(rest.slice(1));
    const ok = tails.some(t => ANGLO_SUFFIXES.includes(t) || (/[gc]$/.test(base) && t.startsWith('i') && ANGLO_SUFFIXES.includes(t.slice(1))));
    if (ok) found.push(r);
  }
  return found;
}
const EXPAND_CAP = 24;
const EXPANDED_WEIGHT = 0.7;
// A translation found all over the catalog ranks noise. The row floor keeps small catalogs translated.
const EXPAND_COMMON = { share: 0.05, rows: 20 };

// Request word -> English terms added for it; never duplicates or terms already in the request, EXPAND_CAP in total.
function expansions(terms, table = EXPAND) {
  const present = new Set(terms);
  const byWord = new Map();
  let total = 0;
  for (const t of terms) {
    for (const [key, en] of table) {
      const hit = key.endsWith('*') ? t.startsWith(key.slice(0, -1)) : t === key;
      if (!hit) continue;
      for (const e of en) {
        if (present.has(e) || total >= EXPAND_CAP) continue;
        present.add(e);
        total++;
        if (!byWord.has(t)) byWord.set(t, []);
        byWord.get(t).push(e);
      }
    }
    for (const e of anglicisms(t)) {
      if (present.has(e) || total >= EXPAND_CAP) continue;
      present.add(e);
      total++;
      if (!byWord.has(t)) byWord.set(t, []);
      byWord.get(t).push(e);
    }
  }
  return byWord;
}

// English terms to add for the Italian words of a request (flattened `expansions`).
function expandTerms(terms, table = EXPAND) {
  return [...expansions(terms, table).values()].flat();
}

function quoted(term) { return `"${term.replaceAll('"', '')}"`; }

// Agents are named with a one-line description, so they cost little: two extra slots are reserved for the best
// agent hits, ranked among agents only. Otherwise a skill or command that scores far higher on the same words
// pushes every agent out of the shared top-3 by the relative cut.
const AGENT_SLOTS = 2;

// Rows of capability_fts containing `term`, cached per connection (one query per term).
const DF_CACHE = new WeakMap();
function docFreq(db, term) {
  let c = DF_CACHE.get(db);
  if (!c) { c = { total: null, terms: new Map() }; DF_CACHE.set(db, c); }
  // Without a count nothing is common: no term is dropped.
  if (c.total === null) c.total = db.prepare('SELECT COUNT(*) AS n FROM capability_fts').get()?.n ?? 0;
  if (!c.terms.has(term)) c.terms.set(term, db.prepare('SELECT COUNT(*) AS n FROM capability_fts WHERE capability_fts MATCH ?').get(quoted(term))?.n ?? 0);
  return { df: c.terms.get(term), total: c.total };
}

// IDF-like filter: expanded terms present in more than maxDf of the rows are dropped. A limit set by the
// caller applies as it is; the default one has the row floor.
function dropCommon(db, expanded, opts) {
  const chosen = opts.maxDf ?? process.env.FSR_EXPAND_MAX_DF;
  const maxDf = Number.parseFloat(chosen ?? (process.env.FSR_EXPAND === 'base' ? '' : EXPAND_COMMON.share));
  const floor = chosen === undefined ? EXPAND_COMMON.rows : 0;
  if (!(maxDf > 0)) return;
  for (const [w, list] of [...expanded]) {
    const kept = list.filter(e => { const { df, total } = docFreq(db, e); return df <= Math.max(floor, maxDf * total); });
    if (kept.length) expanded.set(w, kept); else expanded.delete(w);
  }
}

// The FTS expression of a request: its words, their translations and any canonical term.
function ftsQuery(db, query, opts) {
  const terms = queryTerms(query);
  if (terms.length < LIMITS.minTerms) return null;
  // Coverage stays measured on the request's own words: a word counts 1 if the hit contains it, EXPANDED_WEIGHT
  // if only one of its translations is there (see `expansions`).
  const expanded = expansions(terms, opts.expand || EXPAND);
  dropCommon(db, expanded, opts);
  const canonical = (opts.canonical || []).flatMap(queryTerms);
  const searchTerms = terms.concat([...expanded.values()].flat());
  const match = searchTerms.concat(canonical.filter(term => !searchTerms.includes(term)))
    .map(quoted).join(' OR ');
  return { terms, expanded, match };
}

// Ids of the rows that hold `term`, read once per connection: one query per term instead of one per term and hit.
const HOLDERS = new WeakMap();
function holders(db, term) {
  let byTerm = HOLDERS.get(db);
  if (!byTerm) HOLDERS.set(db, byTerm = new Map());
  let ids = byTerm.get(term);
  if (!ids) {
    ids = new Set(db.prepare('SELECT capability_id AS id FROM capability_fts WHERE capability_fts MATCH ?')
      .all(quoted(term)).map(row => row.id));
    byTerm.set(term, ids);
  }
  return ids;
}

// Names each connection opened by `openIndex` leaves out.
const HIDDEN = new WeakMap();

// True when `dir` is `root` or below it. `paths` is path.win32 there: it ignores case and accepts both separators.
function within(root, dir, paths = path) {
  const rest = paths.relative(root, dir);
  return rest !== '..' && !rest.startsWith(`..${paths.sep}`) && !paths.isAbsolute(rest);
}

// Table fsr_project_scope (older indexes have none) lists what only the indexed project may see. All of it is
// hidden unless `cwd` resolves to a directory inside that project; an unreadable path counts as outside.
function hiddenFrom(db, cwd) {
  if (!db.prepare("SELECT 1 FROM sqlite_master WHERE name='fsr_project_scope'").get()) return [];
  const rows = db.prepare('SELECT name, root FROM fsr_project_scope').all();
  try {
    if (path.isAbsolute(cwd) && within(fs.realpathSync.native(rows[0].root), fs.realpathSync.native(cwd))) return [];
  } catch { /* missing or unreadable */ }
  return rows.map(row => row.name);
}

// The only way an event reads an index. The temp view shadows `capabilities` for every query of the
// connection, so hidden resources are gone before any ranking limit, whatever route asks.
function openIndex(file, cwd) {
  const { DatabaseSync } = require('node:sqlite');
  const db = new DatabaseSync(file, { readOnly: true });
  try {
    const names = hiddenFrom(db, cwd);
    if (names.length) {
      const list = names.map(name => `'${String(name).replaceAll("'", "''")}'`).join(',');
      db.exec(`CREATE TEMP VIEW capabilities AS SELECT * FROM main.capabilities WHERE name NOT IN (${list})`);
    }
    HIDDEN.set(db, new Set(names));
    return db;
  } catch (error) {
    db.close();
    throw error;
  }
}

// Enabled rows by BM25 (ties by name), before any cut.
function ranked(db, match, n, { only, eligible } = {}) {
  return db.prepare(
    `SELECT f.capability_id AS id, c.name AS name, c.kind AS kind, bm25(capability_fts,${WEIGHTS}) AS score
     FROM capability_fts f JOIN capabilities c ON c.id = f.capability_id
     WHERE capability_fts MATCH ? AND c.status = 'enabled'${only ? " AND c.name LIKE 'agent--%'" : ''}
       ${eligible ? 'AND c.name IN (SELECT value FROM json_each(?))' : ''}
     ORDER BY score, c.name LIMIT ?`).all(match, ...(eligible ? [JSON.stringify(eligible)] : []), n);
}

function search(db, query, opts = {}) {
  const { limit } = LIMITS;
  // anyScore drops both score cuts (bm25 scores are negative); the caller then asks for other evidence.
  const { threshold, relative } = opts.anyScore ? { threshold: 0, relative: 0 } : LIMITS;
  const request = ftsQuery(db, query, opts);
  if (!request) return [];
  const { terms, expanded, match } = request;
  const run = (only, n) => ranked(db, match, n, { only, eligible: opts.eligible });
  const slots = opts.limit ?? limit;
  const keep = rows => rows.filter(r => r.score <= threshold && r.score <= rows[0].score * relative);
  const hits = keep(run(false, slots * 3)).slice(0, slots);
  const named = new Set(hits.map(h => h.id));
  const have = hits.filter(h => h.name.startsWith('agent--')).length;
  for (const r of keep(run(true, AGENT_SLOTS * 3)).filter(r => !named.has(r.id)).slice(0, Math.max(0, AGENT_SLOTS - have))) hits.push(r);
  for (const hit of hits) {
    let matched = 0, weighted = 0, literal = 0;
    for (const t of terms) {
      if (holders(db, t).has(hit.id)) { matched++; weighted++; literal++; continue; }
      if ((expanded.get(t) || []).some(e => holders(db, e).has(hit.id))) { matched++; weighted += EXPANDED_WEIGHT; }
    }
    hit.literal = literal;
    hit.matched = matched;
    hit.weighted = weighted;
    hit.terms = terms.length;
  }
  return hits;
}

function strong(hit, env = {}) {
  const coverage = Number.parseFloat(env.FSR_STRONG_COVERAGE ?? '');
  const cap = Number.parseInt(env.FSR_STRONG_CAP ?? '', 10);
  const need = Number.isFinite(coverage) ? coverage : STRONG.coverage;
  return hit.matched >= STRONG.minMatched
    && (hit.weighted ?? hit.matched) / Math.min(hit.terms, cap > 0 ? cap : STRONG.cap) >= need;
}

// sources.json of an index: staged folder -> real name and kind; empty when unavailable.
function readSources(dir) {
  try { return JSON.parse(fs.readFileSync(path.join(dir, 'sources.json'), 'utf8')) || {}; }
  catch { return {}; }
}

function describe(dir, hit, sources = readSources(dir)) {
  // Staged folders are named agent--<name> / cmd--<name>; sources.json maps them back to the real name.
  const { name: staged, matched, weighted, terms } = hit;
  const coverage = { staged, matched, weighted, terms };
  const entry = sources[staged];
  if (entry) return { name: entry.name, kind: entry.kind, ...coverage };
  return { name: staged.replace(/^(?:agent|cmd)--/, ''), kind: hit.kind, ...coverage };
}

const BODY_KINDS = new Set(['skill', 'command']);

function stripFrontmatter(text) {
  return text.replace(/^﻿/, '').replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, '').replace(/\r\n?/g, '\n').trim();
}

// Paths stay absolute (the model reads them) but always use '/', so output does not depend on the platform.
function posix(p) { return String(p).replaceAll('\\', '/'); }

// Short, stable fingerprint of the index (signature written by init_index); empty when unavailable.
function indexTag(dir) {
  try {
    const sig = JSON.parse(fs.readFileSync(path.join(dir, 'index.json'), 'utf8')).signature;
    if (typeof sig === 'string' && /^[0-9a-f]{12,}$/i.test(sig)) return ` [index ${sig.slice(0, 12).toLowerCase()}]`;
  } catch { /* no signature */ }
  return '';
}

// Caps the whole additionalContext at `limit` bytes (cut on a UTF-8 boundary, fixed notice appended).
function capTotal(text, limit) {
  if (Buffer.byteLength(text, 'utf8') <= limit) return { text, visibleLength: text.length };
  const notice = `\n[output truncated at ${limit} bytes]`;
  const prefix = clip(text, limit - Buffer.byteLength(notice, 'utf8')).text;
  return { text: prefix + notice, visibleLength: prefix.length };
}

// Frontmatter keys with a runtime effect that plain injected text cannot reproduce (permissions, model, forked
// subagent, hooks...). A skill declaring any of them must be invoked through the Skill tool, never hidden.
const RUNTIME_KEYS = new Set(['allowed-tools', 'disallowed-tools', 'model', 'effort', 'context', 'agent', 'hooks', 'background']);

function runtimeKeys(text) {
  const fm = /^﻿?---\r?\n([\s\S]*?)\r?\n---/.exec(text);
  if (!fm) return [];
  return fm[1].split(/\r?\n/).map(l => /^([\w-]+):/.exec(l)?.[1]).filter(k => k && RUNTIME_KEYS.has(k));
}

function clip(text, limit) {
  const buf = Buffer.from(text, 'utf8');
  if (buf.length <= limit) return { text, cut: false };
  return { text: buf.subarray(0, limit).toString('utf8').replace(/�+$/, ''), cut: true };
}

function sessionFile(home, sessionId) {
  if (typeof sessionId !== 'string' || !/^[\w-]{1,128}$/.test(sessionId)) return null;
  return path.join(home, 'sessions', `${sessionId}.json`);
}

function readInjected(file) {
  if (!file) return new Set();
  try { return new Set(JSON.parse(fs.readFileSync(file, 'utf8'))); } catch { return new Set(); }
}

function writeInjected(file, set) {
  if (!file) return;
  try {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, JSON.stringify([...set]));
  } catch { /* dedup is best effort */ }
}

// One-line `description` from an agent's staged definition (never its body: Claude Code loads that only into the
// subagent). Needed when the agent listing is compacted to names (fsr-agent-listing mod). '' when unavailable.
function frontmatterField(raw, key) {
  const fm = /^﻿?---\r?\n([\s\S]*?)\r?\n---/.exec(raw);
  if (!fm) return '';
  const lines = fm[1].split(/\r?\n/);
  const at = lines.findIndex(l => l.startsWith(`${key}:`));
  if (at < 0) return '';
  let value = lines[at].slice(key.length + 1);
  if (/^\s*[|>][-+]?\s*$/.test(value)) {  // YAML block scalar: the indented lines that follow
    const block = [];
    for (const l of lines.slice(at + 1)) { if (!/^\s+\S/.test(l)) break; block.push(l.trim()); }
    value = block.join(' ');
  }
  return value.trim().replace(/^(['"])([\s\S]*)\1$/, '$2').replace(/\s+/g, ' ');
}

// The published generation of the base index; without the resolver (older or Codex-only install), `home`.
function baseProfile(home, agent) {
  try { return {home: require('./fsr-index-profile.cjs').resolveGeneration(home, agent), profile: 'base'}; }
  catch { return {home, profile: 'base'}; }
}

// Resolved once per event: index, tag, definitions and quoted paths all come from the returned home.
function indexProfile(home, agent, event, env) {
  if (agent === 'claude' && env.FSR_DISTILLED_INDEX === '1') {
    try {
      const selected = require('./fsr-index-profile.cjs').resolveIndexProfile(home, agent, event, env);
      if (selected.profile !== 'base') return selected;
    } catch { /* Older installs retain lookup in the base index. */ }
  }
  return baseProfile(home, agent);
}

function readSource(home, agent, hit, safeSources) {
  const file = safeSources ? require('./fsr-index-profile.cjs').stagedSource(home, agent, hit.staged)
    : path.join(home, 'sources', agent, hit.staged, 'SKILL.md');
  return file ? fs.readFileSync(file, 'utf8') : '';
}

function agentDescription(home, agent, hit, safeSources) {
  let raw;
  try { raw = readSource(home, agent, hit, safeSources); } catch { return ''; }
  return clip(frontmatterField(raw, 'description'), 300).text;
}

// Each agent is described once per session (key `agent:<name>` in the session file shared with bodies()):
// the line stays in the conversation, so repeating it would only add tokens.
function agentBlock(home, agent, hits, event, env, options) {
  const flag = String(env.FSR_AGENT_DESC ?? 'on').toLowerCase();
  if (['off', '0', 'false', 'no'].includes(flag)) return { text: '', names: [] };
  const file = sessionFile(options.stateHome || home, event.session_id);
  const seen = options.seen ?? readInjected(file);
  const rows = hits.filter(h => h.kind === 'agent' && !seen.has(`agent:${h.name}`))
    .map(h => [h.name, agentDescription(home, agent, h, options.safeSources)]).filter(([, d]) => d);
  if (!rows.length) return { text: '', names: [] };
  for (const [n] of rows) seen.add(`agent:${n}`);
  if (!options.seen) writeInjected(file, seen);
  return {
    text: '\nAgents for this request (Agent tool, subagent_type = name):\n' + rows.map(([n, d]) => `- ${n}: ${d}`).join('\n'),
    names: rows.map(([n]) => n),
  };
}

function bodyHitLimit(env) {
  return Math.max(0, Number.parseInt(env.FSR_BODY_HITS ?? '2', 10) || 0);
}

// Full SKILL.md text (frontmatter removed, size-capped) for the first hits that have one, once per session: the
// limit counts bodies (written now or already in the session), not positions. renderHits records the new ones
// after the total cut.
function bodies(home, agent, hits, event, env, options) {
  const native = new Set();
  const flag = String(env.FSR_INJECT_BODY ?? 'on').toLowerCase();
  if (['off', '0', 'false', 'no'].includes(flag)) return { out: [], native, injected: [] };
  const injected = [];
  const maxHits = bodyHitLimit(env);
  const limit = Math.max(500, Number.parseInt(env.FSR_BODY_LIMIT ?? '8000', 10) || 8000);
  const file = sessionFile(options.stateHome || home, event.session_id);
  const seen = options.seen ?? readInjected(file);
  const out = [];
  const written = new Set();
  let repeated = 0;
  // A reordered selection keeps the priority it gave each hit (bodySlot).
  const queue = hits.map((hit, i) => [hit.bodySlot ?? i, hit]).sort((a, b) => a[0] - b[0]);
  for (const [, hit] of queue) {
    if (out.length + repeated >= maxHits) break;
    if (!BODY_KINDS.has(hit.kind) || hit.bodyEligible === false || (options.bodyIds && !options.bodyIds.has(hit.staged))) continue;
    const skillDir = path.join(home, 'sources', agent, hit.staged);
    let raw;
    try { raw = readSource(home, agent, hit, options.safeSources); } catch { continue; }
    // Skills are hidden from Claude's own list (see hide_skills.py), so every one is injected here. Frontmatter
    // fields that only Claude Code could enforce are declared in the header instead.
    const runtime = runtimeKeys(raw);
    if (written.has(hit.name) || !strong(hit, env)) continue;
    if (seen.has(hit.name)) { repeated++; continue; }
    const body = stripFrontmatter(raw);
    if (!body) continue;
    const { text, cut } = clip(body, limit);
    out.push(`--- ${hit.kind} ${hit.name} (files in ${posix(skillDir)})`
      + (runtime.length ? ` [declared but not enforced: ${runtime.join(', ')}; stay within them]` : '') + ` ---\n${text}`
      + (cut ? `\n[truncated at ${limit} bytes; read ${posix(path.join(skillDir, 'SKILL.md'))} for the rest]` : ''));
    written.add(hit.name);
    injected.push({ name: hit.name.replace(/^(?:agent|cmd)--/, ''), staged: hit.staged, key: hit.name,
      kind: hit.kind, tokens: tokens(text), bodyLength: text.length, clipped: cut });
  }
  return { out, native, injected };
}

// ---- User-facing feedback -------------------------------------------------------------------------------------
// `systemMessage` is shown to the user by Claude Code and never added to the model's context, so it costs no tokens.
// Token counts are estimates (4 bytes per token), always printed with "~".
const tokens = text => Math.ceil(Buffer.byteLength(String(text), 'utf8') / 4);
const compactNum = n => (n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : String(n));
const uiOn = env => !['off', '0', 'false', 'no'].includes(String(env.FSR_UI ?? 'on').toLowerCase());

function boxed(title, lines) {
  const width = Math.max(title.length + 4, ...lines.map(l => [...l].length)) + 2;
  const top = `╭─ ${title} ${'─'.repeat(Math.max(1, width - title.length - 3))}╮`;
  const row = l => `│ ${l}${' '.repeat(width - [...l].length - 1)}│`;
  return [top, ...lines.map(row), `╰${'─'.repeat(width)}╯`].join('\n');
}

function lastJsonLine(file) {
  try {
    const rows = fs.readFileSync(file, 'utf8').trim().split('\n');
    return JSON.parse(rows[rows.length - 1]);
  } catch { return null; }
}

// What the hidden skills/commands would cost in Claude's resident list: "- name: description" per entry.
function hiddenSkills(home) {
  const store = path.join(home, 'hidden-skills');
  let manifest;
  try { manifest = JSON.parse(fs.readFileSync(path.join(store, 'manifest.json'), 'utf8')); } catch { return { count: 0, tokens: 0 }; }
  let chars = 0;
  const seen = new Set();
  for (const [key, file] of Object.entries(manifest)) {
    // The manifest also holds files of plugin versions that are no longer installed: count live ones, once per name.
    if (!fs.existsSync(String(file))) continue;
    let raw;
    try { raw = fs.readFileSync(path.join(store, `${key}.orig`), 'utf8'); } catch { continue; }
    const base = path.basename(String(file));
    const name = frontmatterField(raw, 'name') || (/^skill\.md$/i.test(base) ? path.basename(path.dirname(String(file))) : base.replace(/\.md$/i, ''));
    if (seen.has(name)) continue;
    seen.add(name);
    chars += name.length + Math.min(frontmatterField(raw, 'description').length, 250) + 4;
  }
  const count = seen.size;
  return { count, tokens: Math.ceil(chars / 4) };
}

// Enabled resources by kind, without the hidden ones.
function indexedKinds(dir, db) {
  // Agents and commands are indexed as staged skills: sources.json maps each folder back to its real kind.
  const kinds = { skill: 0, agent: 0, command: 0 };
  try {
    const map = JSON.parse(fs.readFileSync(path.join(dir, 'sources.json'), 'utf8'));
    const hidden = HIDDEN.get(db);
    for (const [name, e] of Object.entries(map)) if (!hidden.has(name) && e && e.kind in kinds) kinds[e.kind]++;
    const total = db.prepare("SELECT COUNT(*) AS n FROM capabilities WHERE status = 'enabled'").get().n;
    kinds.skill = Math.max(0, total - kinds.agent - kinds.command);
  } catch { /* counts stay 0 */ }
  return kinds;
}

function sessionBanner(home, agent, dir, db, env) {
  const kinds = indexedKinds(dir, db);
  const listing = agent === 'claude' ? lastJsonLine(path.join(home, 'mods', 'fsr-agent-listing', 'listing.jsonl')) : null;
  const agents = listing && listing.chars_before > listing.chars_after ? Math.ceil((listing.chars_before - listing.chars_after) / 4) : 0;
  const skills = hiddenSkills(home);
  const total = agents + skills.tokens;
  const lines = [
    `index ${indexTag(dir).replace(/^ \[index |\]$/g, '') || 'n/a'} · ${kinds.skill ?? 0} skills · ${kinds.agent ?? 0} agents · ${kinds.command ?? 0} commands`,
    total ? `saved ~${compactNum(total)} tokens on every turn:` : 'no resident context hidden yet (see hide-skills / agent listing mod)',
  ];
  if (agents) lines.push(`  ▸ agent listing   -${compactNum(agents)}  (${listing.compacted} agents left out)`);
  if (skills.tokens) lines.push(`  ▸ skills/commands -${compactNum(skills.tokens)}  (${skills.count} hidden)`);
  lines.push('relevant ones are injected on demand, marked "◆ FSR"');
  return boxed('◆ FSR · FastSkillRetrieval active', lines);
}

function promptNotice(loaded, agentNames, hits) {
  const lines = [];
  for (const s of loaded) lines.push(`◆ FSR ▸ ${s.kind} injected: ${s.name} (~${compactNum(s.tokens)} tokens)`);
  if (agentNames.length) lines.push(`◆ FSR ▸ agent${agentNames.length > 1 ? 's' : ''} found: ${agentNames.join(', ')}`);
  const shown = new Set([...loaded.map(s => s.name), ...agentNames]);
  const rest = hits.filter(h => !shown.has(h.name)).map(h => h.name);
  if (lines.length && rest.length) lines.push(`◆ FSR ▸ also suggested: ${rest.join(', ')}`);
  return lines.join('\n');
}

// The optional side index is published atomically by fastskillretrieval.compound.
function compoundClauses(prompt) {
  const action = /^(?:delega\w*|affida\w*|chiedi|carica|usa|suggerisci|indicami|trova|seleziona|ask|delegate|load|use|suggest|find|select)\b/i;
  if (!action.test(prompt) || /["“”«»]/.test(prompt)) return [];
  const kinds = {agent: /\b(?:subagents?|subagent[ei]|agents?|agente)\b/i,
    skill: /\bskills?\b/i, command: /\b(?:comand[oi]|commands?)\b/i};
  const accept = (left, right) => {
    const pair = [left, right];
    if (!action.test(right)) return null;
    const types = pair.map(q => Object.keys(kinds).filter(k => kinds[k].test(q)));
    if (types.some(t => t.length !== 1) || types[0][0] === types[1][0]) return null;
    return pair.map((query, i) => {
      const terms = queryTerms(query);
      return {query, kind: types[i][0], terms: [...terms, ...[...expansions(terms).values()].flat()]};
    });
  };
  return require('./fsr-clauses.cjs').divide(prompt, /(?:,?\s+(?:e poi|e|poi|and then|and|then)\s+|;\s*)/gi,
    accept) ?? [];
}

// A clause tells the compound route which names to leave out, when some are hidden.
const excluding = (clause, exclude) => (exclude.length ? {...clause, exclude} : clause);

function compoundHits(db, dir, prompt, env, scoped, sources) {
  if (!env.FSR_COMPOUND_PYTHON || !fs.existsSync(path.join(dir, 'compound.sqlite3'))) return null;
  try {
    const clauses = compoundClauses(prompt);
    if (!clauses.length) return null;
    let plan;
    if (scoped) {
      try { plan = require('./fsr-coding-taxonomy.cjs').compoundScopes(db, prompt, clauses); }
      catch { plan = {status: 'fallback', reason: 'facets_unavailable'}; }
    }
    const exclude = [...HIDDEN.get(db)];
    const request = clauses.map((clause, i) => {
      const match = plan?.matches?.[i];
      const sent = excluding(clause, exclude);
      return match?.names.length ? {...sent, coding_scope: {
        names: match.names, terms: [...match.technology, match.activity].flatMap(queryTerms),
      }} : sent;
    });
    const proc = require('node:child_process').spawnSync(env.FSR_COMPOUND_PYTHON,
      ['-I', '-m', 'fastskillretrieval.compound', 'query', dir, '--policy', env.FSR_COMPOUND_POLICY || 'both'],
      {input: JSON.stringify(request), encoding: 'utf8', timeout: 3000, windowsHide: true});
    if (proc.status !== 0) return null;
    const result = JSON.parse(proc.stdout);
    const names = Array.isArray(result) ? result : result.names;
    if (!Array.isArray(names) || names.length !== 2 || !names.every(n => typeof n === 'string')) return null;
    const used = names.map((name, i) => result.scoped?.[i] === true &&
      request[i].coding_scope?.names.includes(name));
    const lookup = db.prepare("SELECT name,kind FROM capabilities WHERE name=? AND status='enabled'");
    const hits = names.map((name, i) => {
      const row = lookup.get(name);
      if (!row) return null;
      const options = used[i] ? {eligible: [name], canonical: request[i].coding_scope.terms} : {};
      const hit = search(db, clauses[i].query, options).find(h => h.name === name);
      return describe(dir, hit || {...row, matched: 0, weighted: 0, terms: clauses[i].terms.length}, sources());
    });
    if (!hits.every((h, i) => h && h.kind === clauses[i].kind)) return null;
    const taxonomy = plan?.matches ? {
      status: used.some(Boolean) ? 'applied' : 'fallback',
      vocabulary: plan.vocabulary,
      clauses: plan.matches.map((scope, i) => scope ? {
        technology: scope.technology, activity: scope.activity, kind: scope.kind,
        eligible: scope.names.length, applied: !!used[i],
      } : null),
    } : plan;
    return {hits, route: 'compound', taxonomy};
  } catch { return null; }
}

// How much of each loaded body reached the context, where the bodies start at `firstBlock`.
function bodyDelivery(loaded, injected, firstBlock, visibleLength) {
  let offset = firstBlock;
  return loaded.map((block, i) => {
    const item = injected[i];
    const start = offset + block.indexOf('\n') + 1;
    offset += block.length + 2;
    const visible = Math.max(0, Math.min(item.bodyLength, visibleLength - start));
    return { name: item.staged, status: visible === 0 ? 'absent' :
      (visible === item.bodyLength && !item.clipped ? 'full' : 'partial'),
      // Recorded when its block is whole. The first one had all the room a message has, so a cut first body is
      // recorded too: sending it again would not show more.
      recorded: visible > 0 && (visible === item.bodyLength || i === 0) };
  });
}

// Render a selected list through the same delivery path used by UserPromptSubmit.
function renderHits(home, agent, hits, event, env, audit, options = {}) {
  const { out: loaded, native, injected } = bodies(home, agent, hits, event, env, options);
  const dir = path.join(home, 'index', agent);
  let context = `FastSkillRetrieval${indexTag(dir)}: installed tools possibly relevant to this request (use only if they fit): `
    + hits.map(h => `${h.name} (${h.kind}${native.has(h.name) ? ', invoke with the Skill tool' : ''})`).join(', ');
  const described = agentBlock(home, agent, hits, event, env, options);
  context += described.text;
  let firstBlock = 0;
  if (loaded.length) {
    context += '\nTheir instructions follow; apply them directly instead of calling the Skill tool.\n\n';
    firstBlock = context.length;
    context += loaded.join('\n\n');
  }
  const limit = Math.max(1000, Number.parseInt(env.FSR_INJECT_LIMIT ?? '12000', 10) || 12000);
  const { text, visibleLength } = capTotal(context, limit);
  const out = { hookSpecificOutput: { hookEventName: 'UserPromptSubmit', additionalContext: text } };
  const notice = uiOn(env) ? promptNotice(injected, described.names, hits) : '';
  if (notice) out.systemMessage = notice;
  const delivery = bodyDelivery(loaded, injected, firstBlock, visibleLength);
  recordBodies(options.stateHome || home, event, options, injected.filter((_, i) => delivery[i].recorded));
  audit?.({ bodies: delivery.map(({ name, status }) => ({ name, status })),
    contextBytes: Buffer.byteLength(text), capped: visibleLength < context.length });
  return out;
}

function recordBodies(home, event, options, items) {
  if (!items.length) return;
  const file = options.seen ? null : sessionFile(home, event.session_id);
  const seen = options.seen ?? readInjected(file);
  for (const item of items) seen.add(item.key);
  writeInjected(file, seen);
}

function intentDecision(prompt, agent, mode, hits, env) {
  const setting = env.FSR_INTENT_MODE ?? 'enforce';
  if (!hits.length) return {mode: setting, decision: 'skip', reason: 'no_candidates'};
  if (agent !== 'claude' || mode !== 'inject' || !['shadow', 'enforce'].includes(setting)) {
    return {mode: setting, decision: 'skip', reason: 'disabled'};
  }
  try {
    return {mode: setting, ...require('./fsr-intent.cjs').evaluate(prompt)};
  } catch {
    // Older installs and missing assets leave retrieval available.
    return {mode: setting, decision: 'skip', reason: 'model_unavailable'};
  }
}

function emptyDelivery() {
  return {bodies: [], contextBytes: 0, capped: false};
}

function shadowDelivery(dataHome, home, agent, hits, event, env, intent, route, safeSources) {
  const seen = readInjected(sessionFile(home, event.session_id));
  return require('./fsr-candidate-shadow.cjs').previewCandidates(hits, intent, route, strong, env,
    (projected, bodyIds) => {
      let delivery = emptyDelivery();
      if (projected.length) renderHits(dataHome, agent, projected, event, {...env, FSR_UI: 'off'},
        info => { delivery = info; }, {stateHome: home, seen, bodyIds, safeSources});
      return delivery;
    });
}

// Requested-type selection over the lexical result. `raw` are the search hits behind `selected`. Any problem
// (older index, missing asset) leaves the previous result.
function selectTyped(db, prompt, raw, selected, sources) {
  try {
    const plan = require('./fsr-coding-taxonomy.cjs').selectType(
      db, prompt, raw, search, name => sources()[name]?.kind);
    if (!plan) return null;
    const before = new Map(selected.map((hit, i) => [hit.staged, { ...hit, bodySlot: i }]));
    // A hit that only this route brings in never gets its text injected.
    const hits = plan.hits.map(hit => before.get(hit.name)
      ?? { ...describe(null, hit, sources()), bodyEligible: false });
    const order = hits.map(hit => hit.staged);
    return { hits, kind: plan.kind, order, added: order.filter(name => !before.has(name)),
      removed: [...before.keys()].filter(name => !order.includes(name)) };
  } catch { return null; }
}

// The two actions of the request, [] when it has one; a missing asset leaves the previous behaviour.
function requestClauses(prompt) {
  try { return require('./fsr-clauses.cjs').split(prompt); } catch { return []; }
}

// One resource per action, after the lexical and requested-type routes. Any problem leaves their result.
function selectClauses(db, clauses, selected, sources) {
  try {
    return require('./fsr-clauses.cjs').select(db, clauses, selected, {
      search, kindOf: name => sources()[name]?.kind, add: hit => describe(null, hit, sources()),
    });
  } catch { return null; }
}

// Folder catalog evidence, after the lexical and requested-type routes. Any problem (older index, missing
// asset, contradictory table) leaves their result and is named in the diagnostics.
function selectDirectory(db, prompt, selected, env, sources, mode) {
  const started = performance.now();
  let result;
  try {
    const directory = require('./fsr-directory.cjs');
    result = directory.select(db, prompt, selected, {
      sources: sources(), search, strong: hit => strong(hit, env),
      add: hit => describe(null, hit, sources()), extend: env.FSR_DIRECTORY_EXTEND === '1',
      maxHits: LIMITS.limit + AGENT_SLOTS,
    });
    result.version = directory.VERSION;
  } catch (error) {
    result = {reason: error.message === 'incoherent' ? 'incoherent_table' : 'error', hits: selected};
  }
  const {hits, ...report} = result;
  return {hits, report: {mode, ...report, ms: Math.round((performance.now() - started) * 100) / 100}};
}

// A selection stage changes the result in 'apply'; in 'shadow' it only tells the diagnostics what it would do.
const stageRuns = (mode, capture) => mode === 'apply' || (mode === 'shadow' && Boolean(capture));

// The result of a stage that runs: its difference for the diagnostics, its selection only in 'apply'.
function settle(mode, found, selected) {
  if (!found) return {selected};
  const { hits, ...difference } = found;
  return { selected: mode === 'apply' ? hits : selected, report: { mode, ...difference } };
}

// The request as retrieval sees it: its two actions, if any, and the text to search.
function readRequest(prompt, env, capture) {
  const clauseMode = env.FSR_CLAUSE_MODE ?? 'apply';
  const clauses = stageRuns(clauseMode, capture) ? requestClauses(prompt) : [];
  const actions = clauses.filter(clause => !clause.negated);
  // A negated action is not searched for.
  const query = clauseMode === 'apply' && actions.length && actions.length < clauses.length
    ? actions[0].text : prompt;
  return { clauseMode, actions, query };
}

// The search scoped by the facets of the request, when the coding taxonomy is on.
function facetRetrieval(db, query, codingMode) {
  if (codingMode !== '1' && codingMode !== 'all') return undefined;
  try {
    return require('./fsr-coding-taxonomy.cjs').retrieve(db, query, search, LIMITS.limit + AGENT_SLOTS);
  } catch { return {status: 'fallback', reason: 'facets_unavailable'}; }
}

// How the partial fallback runs: its mode and whether it changes the selection; null when it does not run.
function fallbackRun(taxonomy, { env, mode, capture }) {
  if (taxonomy?.reason !== 'ambiguous_or_unscoped' || mode !== 'inject') return null;
  const fallbackMode = env.FSR_CODING_FALLBACK ?? 'names';
  const applies = fallbackMode === 'apply' || fallbackMode === 'names';
  if (!applies && !(fallbackMode === 'shadow' && capture)) return null;
  return { fallbackMode, applies };
}

// A request the facets cannot scope may still name a technology or a type: the projection that puts such a
// partial match forward, applied to the selection or only forecast. Null when there is none.
function partialProjection(db, dir, request, taxonomy, baseline, sources) {
  const fallback = fallbackRun(taxonomy, request);
  if (!fallback) return null;
  const { env, query } = request;
  const { fallbackMode, applies } = fallback;
  try {
    const plan = require('./fsr-coding-taxonomy.cjs').partialFallback(db, query, baseline, search, {
      isStrong: hit => strong(hit, env), limit: LIMITS.limit, agentSlots: AGENT_SLOTS, bodyLimit: bodyHitLimit(env),
    });
    if (!plan) return null;
    const items = fallbackMode === 'names'
      ? plan.items.map(item => ({...item, bodyEligible: false})) : plan.items;
    return {
      applies, raw: plan.hits,
      hits: plan.hits.map((hit, i) => ({...describe(dir, hit, sources()), bodyEligible: items[i].bodyEligible})),
      report: {mode: fallbackMode, technology: plan.technology, kind: plan.kind, items},
    };
  } catch { return null; /* Older indexes may lack the facet tables. Use ordinary lexical retrieval. */ }
}

// Requested type first. `raw` are the search hits behind `selected`.
function typeStage(db, { env, capture, query }, raw, selected, sources) {
  const mode = env.FSR_TYPE_MODE ?? 'apply';
  if (!stageRuns(mode, capture)) return {selected};
  return settle(mode, selectTyped(db, query, raw, selected, sources), selected);
}

// One resource per action when the request has two.
function clauseStage(db, { actions, clauseMode }, selected, sources) {
  if (actions.length !== 2) return {selected};
  return settle(clauseMode, selectClauses(db, actions, selected, sources), selected);
}

// Folder catalog order. Two recognised actions keep one result each: the catalog does not reorder across them.
function directoryStage(db, { agent, env, capture, query }, selected, sources, perAction) {
  const mode = agent === 'claude' ? env.FSR_DIRECTORY_MODE : undefined;
  if (!stageRuns(mode, capture) || perAction) return {selected};
  const found = selectDirectory(db, query, selected, env, sources, mode);
  return {selected: mode === 'apply' ? found.hits : selected, report: found.report};
}

// The selection stages in their order, each on the result of the one before.
function selectionStages(db, request, raw, initial, sources, facetClauses) {
  const typing = typeStage(db, request, raw, initial, sources);
  const division = clauseStage(db, request, typing.selected, sources);
  const perAction = facetClauses?.length > 1 || division.report?.mode === 'apply';
  const directory = directoryStage(db, request, division.selected, sources, perAction);
  return {hits: directory.selected, typing: typing.report, division: division.report, directory: directory.report};
}

// What the stages start from: the partial projection when it applies, else the baseline with the projection,
// if any, kept as a forecast. `raw` are the search hits behind `hits`.
function startingSelection(dir, partial, baseline, sources) {
  if (partial?.applies) return { raw: partial.raw, hits: partial.hits };
  return { raw: baseline, hits: baseline.map(h => describe(dir, h, sources())), forecast: partial?.hits };
}

function lexicalLookup(db, dir, request, codingMode, sources) {
  const taxonomy = facetRetrieval(db, request.query, codingMode);
  const {hits, ...decision} = taxonomy || {};
  const baseline = hits || search(db, request.query);
  const partial = partialProjection(db, dir, request, taxonomy, baseline, sources);
  if (partial) decision.partial = partial.report;
  const from = startingSelection(dir, partial, baseline, sources);
  const selection = selectionStages(db, request, from.raw, from.hits, sources, decision.clauses);
  return {...selection, forecast: from.forecast, route: 'lexical',
    taxonomy: taxonomy ? decision : undefined};
}

// The index one event reads: the profile in use, its connection, and sources.json read at most once per index.
function eventIndex(active) {
  const loaded = new Map();
  const index = { active, db: null, dir: undefined,
    sources: () => loaded.get(index.dir) ?? loaded.set(index.dir, readSources(index.dir)).get(index.dir) };
  return index;
}

// Retrieval on the current profile of `index`, which keeps the connection for the caller to close.
function lookup(index, request) {
  const { event, agent, env } = request;
  index.dir = path.join(index.active.home, 'index', agent);
  index.db = openIndex(path.join(index.dir, 'registry.sqlite3'), event.cwd);
  const { db, dir, sources } = index;
  const codingMode = agent === 'claude' ? (env.FSR_CODING_TAXONOMY ?? '1') : undefined;
  return compoundHits(db, dir, event.prompt, env, codingMode === 'all', sources)
    ?? lexicalLookup(db, dir, request, codingMode, sources);
}

// Steps back towards the base index while the profile in use fails.
function lookupWithFallback(index, request) {
  const { home, agent } = request;
  for (;;) {
    try {
      return lookup(index, request);
    } catch (error) {
      if (index.active.home === home) throw error; // nothing left to fall back to
      index.db?.close();
      index.db = null;
      index.active = index.active.profile === 'distilled' ? baseProfile(home, agent) : {home, profile: 'base'};
    }
  }
}

// What the diagnostics keep of a selection, before any forecast.
function baseSnapshot({ db, dir, active }, { mode }, result, { intent, suppressed, shown }) {
  const { hits, route, taxonomy } = result;
  const description = db.prepare('SELECT f.description FROM capability_fts f JOIN capabilities c ON c.id=f.capability_id WHERE c.name=? LIMIT 1');
  const snapshot = {
    schema_version: 2,
    retrieval_mode: mode,
    index_version: indexTag(dir),
    index_profile: active.profile,
    retrieval_route: route,
    candidates: hits.map(hit => ({
      name: hit.name, kind: hit.kind, id: hit.staged,
      description: description.get(hit.staged)?.description || ''
    })),
    shown_candidates: shown.map(hit => hit.staged),
    intent_filter: {...intent, applied: suppressed},
    injected_context: '',
    delivery: emptyDelivery()
  };
  if (taxonomy) snapshot.coding_taxonomy = taxonomy;
  if (result.typing) snapshot.type_selection = result.typing;
  if (result.division) snapshot.clause_selection = result.division;
  if (result.directory) snapshot.directory_catalog = result.directory;
  return snapshot;
}

// What applying the partial projection would have delivered, added to its report.
function forecastPartial({ active }, request, { forecast, taxonomy }, safeSources) {
  const { event, agent, env, mode, home } = request;
  try {
    const prediction = intentDecision(event.prompt, agent, mode, forecast, env);
    const visible = prediction.mode === 'enforce' && prediction.decision === 'suppress' ? [] : forecast;
    let delivery = emptyDelivery();
    if (visible.length) renderHits(active.home, agent, visible, event, env, info => { delivery = info; },
      {stateHome: home, seen: readInjected(sessionFile(home, event.session_id)), safeSources});
    taxonomy.partial.shadow = {shown_candidates: visible.map(hit => hit.staged), delivery};
  } catch { /* The forecast must never interrupt the real delivery. */ }
}

// The diagnostics record of one event, with its optional forecasts.
function captureSnapshot(index, request, result, outcome) {
  const { event, agent, env, mode, home } = request;
  const snapshot = baseSnapshot(index, request, result, outcome);
  if (result.forecast) forecastPartial(index, request, result, outcome.safeSources);
  if (agent === 'claude' && env.FSR_CANDIDATE_MODE === 'shadow') {
    try {
      snapshot.candidate_shadow = shadowDelivery(index.active.home, home, agent, mode === 'suggest' ? [] : result.hits,
        event, env, outcome.intent, result.route, outcome.safeSources);
    } catch { /* Optional forecasts cannot interrupt the real delivery. */ }
  }
  return snapshot;
}

// Miss log: only requests that found nothing, and only their search terms (never the prompt text).
function logMiss(home, agent, prompt) {
  fs.appendFileSync(path.join(home, 'suggestions.jsonl'),
    JSON.stringify({ at: new Date().toISOString(), agent, terms: queryTerms(prompt).slice(0, 12), hits: [] }) + '\n');
}

// What of the selection reaches the model: nothing in suggest mode or when the intent filter suppresses it.
function filterByIntent({ event, agent, env, mode }, hits) {
  const intent = intentDecision(event.prompt, agent, mode, hits, env);
  const suppressed = intent.mode === 'enforce' && intent.decision === 'suppress';
  return { intent, suppressed, shown: mode !== 'suggest' && !suppressed ? hits : [] };
}

// Filters the selection by intent, records it for the diagnostics and renders what is left.
function deliver(index, request, result) {
  const { event, agent, env, mode, home, capture } = request;
  const { hits } = result;
  const filtered = filterByIntent(request, hits);
  const { shown } = filtered;
  const safeSources = index.active.home !== home;
  const snapshot = capture ? captureSnapshot(index, request, result, { ...filtered, safeSources }) : undefined;
  if (!shown.length) {
    capture?.(snapshot, index.active.home);
    if (mode === 'suggest' && !hits.length) logMiss(home, agent, event.prompt);
    return null;
  }
  const audit = snapshot ? info => { snapshot.delivery = info; } : undefined;
  const out = renderHits(index.active.home, agent, shown, event, env, audit, {stateHome: home, safeSources});
  capture?.({...snapshot, injected_context: out.hookSpecificOutput.additionalContext}, index.active.home);
  return out;
}

function run(event, agent, env = process.env, capture) {
  const mode = env.FSR_MODE || 'inject';
  if (mode === 'off' || typeof event.prompt !== 'string') return null;
  const home = env.FSR_HOME || path.join(os.homedir(), '.fsr');
  const index = eventIndex(indexProfile(home, agent, event, env));
  const request = { event, agent, env, capture, mode, home, ...readRequest(event.prompt, env, capture) };
  try {
    return deliver(index, request, lookupWithFallback(index, request));
  } catch { return null; } finally { try { index.db?.close(); } catch { /* ignore */ } }
}

// Candidates reported by the diagnostics.
const DIAGNOSE_POOL = 20;

// Why `diagnose` did not see a candidate delivered: the first reason, or null when it was.
function dropReason(row, { delivered, selected, global, best }) {
  if (delivered.has(row.name)) return null;
  if (selected.has(row.name)) return 'suppressed';
  if (row.score > LIMITS.threshold) return 'threshold';
  if (row.score > best(row) * LIMITS.relative) return 'relative';
  return global.has(row.name) ? 'type' : 'position';
}

// Benchmark diagnostics, never reached from run/main: the best candidates by BM25 before any cut, each with the
// first reason it was not delivered (threshold, relative, position, type, suppressed) or null. Writes nothing.
function diagnose(event, agent, env = process.env) {
  let snapshot, active;
  // No session id and suggest/candidate modes off: the replay renders but never records anything.
  run({ ...event, session_id: undefined }, agent, { ...env, FSR_MODE: 'inject', FSR_CANDIDATE_MODE: 'off' },
    (value, used) => { snapshot = value; active = used; });
  if (!snapshot) return [];
  let db;
  try {
    db = openIndex(path.join(active, 'index', agent, 'registry.sqlite3'), event.cwd);
    const request = ftsQuery(db, event.prompt, {});
    if (!request) return [];
    const pool = ranked(db, request.match, DIAGNOSE_POOL);
    const isAgent = row => row.name.startsWith('agent--');
    const bestAgent = pool.find(isAgent)?.score;
    const seen = {
      // What the unscoped, untyped search would select: losing one of these later is a type decision.
      global: new Set(search(db, event.prompt).map(hit => hit.name)),
      selected: new Set(snapshot.candidates.map(hit => hit.id)),
      delivered: new Set(snapshot.shown_candidates),
      best: row => (isAgent(row) ? bestAgent : pool[0].score),
    };
    return pool.map((row, i) => ({ id: row.name, score: row.score, rank: i + 1, reason: dropReason(row, seen) }));
  } catch { return []; } finally { db?.close(); }
}

const learningEnabled = mode => ['collect', 'auto', 'manual'].includes(mode);
const learningTip = 'Usa /fsr-learn-auto per distillare tutto il catalogo attivo e poi analizzare i casi d’uso '
  + 'raccolti nella sessione. Usa /fsr-learn-manual per rivedere i casi incerti.';
const learningOff = 'La raccolta FSR per il learning è disattivata (valore predefinito): non c’è nulla da '
  + 'revisionare. Per attivarla avvia Claude Code con FSR_LEARNING_MODE=collect. Comunicalo e termina.';

// SessionStart: a banner for the user only (systemMessage), nothing is added to the model's context.
function start(event, agent, env = process.env) {
  if (!uiOn(env) || (env.FSR_MODE || 'inject') === 'off' || event.source === 'compact') return null;
  const home = env.FSR_HOME || path.join(os.homedir(), '.fsr');
  const active = indexProfile(home, agent, event, env);
  const profiles = [active];
  if (active.profile === 'distilled') profiles.push(baseProfile(home, agent));
  if (profiles.at(-1).home !== home) profiles.push({home, profile: 'base'});
  for (const candidate of profiles) {
    const dir = path.join(candidate.home, 'index', agent);
    const file = path.join(dir, 'registry.sqlite3');
    let db;
    try {
      if (!fs.existsSync(file)) continue;
      db = openIndex(file, event.cwd);
      // Keep the prefix on its own line so the banner's box stays at column zero.
      const tip = agent === 'claude' && learningEnabled(env.FSR_LEARNING_MODE)
        ? '\n' + learningTip : '';
      const notice = candidate.profile === 'distilled' ? 'FastSkillRetrieval ready (distilled index):\n' :
        'FastSkillRetrieval ready:\n';
      return { systemMessage: notice + sessionBanner(home, agent, dir, db, env) + tip };
    } catch { /* Try the base catalogue if an experimental index disappeared. */ }
    finally { try { db?.close(); } catch { /* ignore */ } }
  }
  return null;
}

// `install` leaves a marker file; the first session or prompt afterwards tells the user, once, what to do next.
// The text goes out as `systemMessage`, so it reaches the user and never the model's context.
function installNotice(agent, env = process.env) {
  if ((env.FSR_MODE || 'inject') === 'off') return null;
  const marker = path.join(env.FSR_HOME || path.join(os.homedir(), '.fsr'), `installed-${agent}`);
  try {
    if (!fs.existsSync(marker)) return null;
    fs.unlinkSync(marker);
    return 'FastSkillRetrieval is now installed in this agent.\n'
      + 'Run /fsr-init-index once to index your skills, agents and commands: it enables the automatic, '
      + 'per-request injection of the right agents and skills. Re-run it after installing new plugins.';
  } catch { return null; }
}

// A Claude prompt while learning data is collected: the collector runs the retrieval it records.
function collect(event, agent, learningMode) {
  let out = null;
  let retrieved = false;
  const retrieve = capture => {
    out = run(event, agent, process.env, capture);
    retrieved = true;
    return out;
  };
  try {
    out = require('./fsr-learning.cjs').handle(event, learningMode, retrieve, process.env, openIndex);
  } catch (error) {
    // Busy, denied or broken storage never costs the user the retrieval.
    if (!retrieved && (!event.hook_event_name || event.hook_event_name === 'UserPromptSubmit')) retrieve();
    out = {...out, systemMessage: 'FSR: local learning storage unavailable (' + (error.code || 'error') + ').'};
  }
  return out;
}

function main() {
  let event;
  try { event = JSON.parse(fs.readFileSync(0, 'utf8').replace(/^﻿/, '')); } catch { return; }
  const agent = process.argv[2] || 'claude';
  let out = null;
  const learningMode = process.env.FSR_LEARNING_MODE ?? 'off';
  if (event.hook_event_name === 'SessionStart') out = start(event, agent);
  else if (agent === 'claude' && process.env.FSR_MODE !== 'off' && learningEnabled(learningMode)) {
    out = collect(event, agent, learningMode);
  } else if (!event.hook_event_name || event.hook_event_name === 'UserPromptSubmit') {
    const command = agent === 'claude' && process.env.FSR_MODE !== 'off'
      && /^\/fsr-learn-(auto|manual)$/.test(String(event.prompt).trim());
    out = command ? {hookSpecificOutput: {hookEventName: 'UserPromptSubmit', additionalContext: learningOff}}
      : run(event, agent);
  }
  const note = installNotice(agent);
  if (note) out = { ...out, systemMessage: out && out.systemMessage ? `${note}\n\n${out.systemMessage}` : note };
  if (out) process.stdout.write(JSON.stringify(out));
}
if (require.main === module) main();
module.exports = { compoundClauses, queryTerms, expandTerms, expansions, anglicisms, ANGLO_ROOTS, search, strong, describe, renderHits, run, diagnose, start, within, STRONG, EXPAND };
