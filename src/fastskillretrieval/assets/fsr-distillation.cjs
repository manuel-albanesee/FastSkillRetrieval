'use strict';

const fs = require('node:fs');
const path = require('node:path');
const {createHash, randomUUID} = require('node:crypto');

const SCHEMA = 1;
const BATCH_SIZE = 8;
const SOURCE_LIMIT = 2400;
const CONTEXT_BUDGET = 9300;
const CATEGORIES = {skill: 'skills', agent: 'agents', command: 'commands'};
const digest = value => createHash('sha256').update(value).digest('hex');
const validId = value => typeof value === 'string' && /^[a-zA-Z0-9][a-zA-Z0-9._-]*$/.test(value);
const cardKey = item => `${CATEGORIES[item.kind]}/${item.id.slice(0, 64)}--${digest(item.id).slice(0, 16)}.md`;

function projectRoot(cwd) {
  if (typeof cwd !== 'string' || !path.isAbsolute(cwd)) return null;
  const start = fs.realpathSync(cwd);
  let current = start;
  while (!fs.existsSync(path.join(current, '.git'))) {
    const parent = path.dirname(current);
    if (parent === current) return start;
    current = parent;
  }
  return current;
}

// A repo can contain a symlink named .fsr. All writes stay under the resolved project.
function ownedDirectory(parent, name) {
  const target = path.join(parent, name);
  try {
    fs.mkdirSync(target, {mode: 0o700});
  } catch (error) {
    if (error.code !== 'EEXIST') throw error;
  }
  if (!fs.lstatSync(target).isDirectory()) throw Error(`FSR: directory locale non utilizzabile (${name})`);
  return target;
}

function vault(project) {
  return ownedDirectory(ownedDirectory(project, '.fsr'), 'distilled');
}

function atomicWrite(target, value) {
  const temp = path.join(path.dirname(target), `.tmp-${randomUUID()}`);
  try {
    fs.writeFileSync(temp, value, {flag: 'wx', mode: 0o600});
    fs.renameSync(temp, target);
  } finally {
    fs.rmSync(temp, {force: true});
  }
}

function source(home, item) {
  if (!validId(item.id)) throw Error('ID risorsa non valido');
  const root = fs.realpathSync(path.join(home, 'sources', 'claude'));
  const file = fs.realpathSync(path.join(root, item.id, 'SKILL.md'));
  if (!file.startsWith(root + path.sep)) throw Error('Definizione esterna alla snapshot FSR');
  return fs.readFileSync(file);
}

function cardFile(root, item) {
  const category = ownedDirectory(root, CATEGORIES[item.kind]);
  return path.join(category, path.basename(cardKey(item)));
}

function readReceipt(root, item) {
  try {
    const file = cardFile(root, item);
    if (!fs.lstatSync(file).isFile()) return null;
    const content = fs.readFileSync(file, 'utf8');
    const header = /^<!-- fsr-card: (\d+) ([0-9a-f]{64}) ([0-9a-f]{64}) -->\n/.exec(content);
    if (!header || Number(header[1]) !== SCHEMA || header[2] !== item.source_sha256) return null;
    if (digest(content.slice(header[0].length)) !== header[3]) return null;
    return {path: cardKey(item), sha256: digest(content), content: content.slice(header[0].length)};
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}

function snapshot(home, openIndex) {
  const index = path.join(home, 'index', 'claude');
  const entries = JSON.parse(fs.readFileSync(path.join(index, 'sources.json'), 'utf8'));
  const db = openIndex(path.join(index, 'registry.sqlite3'));
  try {
    return db.prepare("SELECT name AS id FROM capabilities WHERE status='enabled' ORDER BY name").all().map(({id}) => {
      const item = entries[id];
      if (!validId(id) || !item || !Object.hasOwn(CATEGORIES, item.kind)) {
        throw Error('Catalogo FSR incompleto. Esegui /fsr-init-index.');
      }
      const resource = {id, kind: item.kind, name: item.name, origin: item.origin || null};
      return {...resource, source_sha256: digest(source(home, resource))};
    });
  } finally {
    db.close();
  }
}

function requireText(value, key, max) {
  if (typeof value !== 'string' || !value.trim() || value.length > max) {
    throw Error(`Campo obbligatorio o troppo lungo: ${key}`);
  }
  return value.trim();
}

function list(value, key, min = 0) {
  if (!Array.isArray(value) || value.length < min || value.length > 6) throw Error(`Elenco non valido: ${key}`);
  return value.map(text => requireText(text, key, 250));
}

function validate(report, batch, batchId) {
  if (!report || report.stage !== 'distill' || report.batch_id !== batchId ||
      !Array.isArray(report.cards) || report.cards.length !== batch.length) {
    throw Error('Richiesti stage=distill, batch_id e una scheda per ogni risorsa');
  }
  const given = new Map(report.cards.map(card => [card?.id, card]));
  return batch.map(item => {
    const card = given.get(item.id);
    if (!card || card.source_sha256 !== item.source_sha256) throw Error('Risorsa o revisione fonte non valida');
    return {...item, summary: requireText(card.summary, 'summary', 450),
      use_when: list(card.use_when, 'use_when', 1), avoid_when: list(card.avoid_when, 'avoid_when'),
      prerequisites: list(card.prerequisites, 'prerequisites'), keywords: list(card.keywords, 'keywords'),
      examples_it: list(card.examples_it, 'examples_it', 1), examples_en: list(card.examples_en, 'examples_en', 1)};
  });
}

function writeCard(root, card) {
  const sections = [
    ['Quando usarla', card.use_when], ['Quando evitarla', card.avoid_when],
    ['Prerequisiti', card.prerequisites], ['Parole chiave', card.keywords],
    ['Esempi IT', card.examples_it], ['Esempi EN', card.examples_en],
  ];
  const metadata = [`- ID: ${card.id}`, `- Tipo: ${card.kind}`, `- Origine: ${card.origin || 'catalogo FSR'}`,
    `- Impronta della definizione originale: ${card.source_sha256}`].join('\n');
  const body = `# ${card.name}\n\n${card.summary}\n\n${metadata}\n` +
    sections.map(([title, values]) => `\n## ${title}\n\n${values.map(v => '- ' + v).join('\n') || '—'}\n`).join('');
  atomicWrite(cardFile(root, card), `<!-- fsr-card: ${SCHEMA} ${card.source_sha256} ${digest(body)} -->\n${body}`);
}

// Home of the published index generation; `home` itself when there is none or the resolver is not installed.
function published(home) {
  try { return require('./fsr-index-profile.cjs').resolveGeneration(home, 'claude'); }
  catch { return home; }
}

function workflow(db, session, home, openIndex) {
  let resolved; // once per event, and only when the catalogue is read
  const catalogHome = () => (resolved ??= published(home));
  db.exec('CREATE TABLE IF NOT EXISTS distillation_runs(session TEXT PRIMARY KEY, run TEXT NOT NULL)');
  const record = db.prepare('SELECT run FROM distillation_runs WHERE session=?').get(session);
  let run = record ? JSON.parse(record.run) : null;

  function persist() {
    // The full plan also lives in SQLite, where it shares the queue transaction.
    const root = vault(run.project);
    const runs = ownedDirectory(root, 'runs');
    atomicWrite(path.join(runs, run.id + '.json'), JSON.stringify({
      version: SCHEMA, runId: run.id, profile: run.mode, catalog_sha256: run.catalog_sha256,
      stages: [
        {id: 'distill', dependsOn: [], status: run.phase === 'distill' ? 'pending' : 'pass',
          total: run.catalog.length, completed: run.catalog.length - run.pending.length + run.cursor,
          cards: run.receipts},
        {id: 'review', dependsOn: ['distill'], status: run.phase === 'done' ? 'pass' :
          run.phase === 'review' ? 'in_progress' : 'pending'},
      ],
    }, null, 2) + '\n');
    db.prepare('INSERT OR REPLACE INTO distillation_runs VALUES(?,?)').run(session, JSON.stringify(run));
  }

  return {
    active: () => run,
    begin(mode, cwd) {
      const project = projectRoot(cwd);
      if (!project) return null;
      const catalog = snapshot(catalogHome(), openIndex);
      const catalogHash = digest(JSON.stringify(catalog));
      if (run?.project === project && run.phase !== 'done' && run.catalog_sha256 === catalogHash) {
        run.mode = mode;
        persist();
        return run;
      }
      const root = vault(project);
      const pending = [], receipts = [];
      for (const item of catalog) {
        const receipt = readReceipt(root, item);
        if (receipt) receipts.push({id: item.id, path: receipt.path, sha256: receipt.sha256});
        else pending.push(item);
      }
      run = {
        id: randomUUID(), project, mode, catalog, catalog_sha256: catalogHash,
        pending, receipts, cursor: 0, phase: pending.length ? 'distill' : 'review',
      };
      persist();
      return run;
    },
    dispatch() {
      if (run?.phase !== 'distill') return null;
      return `fase ICM distill, batch ${(run.batches || 0) + 1}; `
        + `${run.catalog.length - run.pending.length + run.cursor}/${run.catalog.length} schede valide`;
    },
    start(agent) {
      const payload = {
        stage: 'distill', run_id: run.id, batch_id: `${run.id}/${run.cursor}`, sources: [],
      };
      for (const item of run.pending.slice(run.cursor, run.cursor + BATCH_SIZE)) {
        const definition = source(catalogHome(), item);
        if (digest(definition) !== item.source_sha256) throw Error('Catalogo cambiato. Riavvia il learning.');
        payload.sources.push({...item,
          definition_excerpt: definition.subarray(0, SOURCE_LIMIT).toString('utf8').replace(/�$/, ''),
          truncated: definition.length > SOURCE_LIMIT});
        if (JSON.stringify(payload).length > CONTEXT_BUDGET) {
          payload.sources.pop();
          break;
        }
      }
      if (!payload.sources.length) throw Error('La definizione supera il budget del batch.');
      run.batch_size = payload.sources.length;
      run.reviewer = agent;
      persist();
      return payload;
    },
    submit(report, commit) {
      const batch = run.pending.slice(run.cursor, run.cursor + run.batch_size);
      const cards = validate(report, batch, `${run.id}/${run.cursor}`);
      if (!commit) return;
      const root = vault(run.project);
      for (const card of cards) {
        if (digest(source(catalogHome(), card)) !== card.source_sha256) throw Error('Catalogo cambiato. Riavvia il learning.');
      }
      const receipts = cards.map(card => {
        writeCard(root, card);
        const receipt = readReceipt(root, card);
        if (!receipt) throw Error('Verifica scheda fallita');
        return {id: card.id, path: receipt.path, sha256: receipt.sha256};
      });
      const next = run.cursor + batch.length;
      if (next === run.pending.length) {
        const accepted = new Map([...run.receipts, ...receipts].map(receipt => [receipt.id, receipt.sha256]));
        for (const item of run.catalog) {
          if (digest(source(catalogHome(), item)) !== item.source_sha256 ||
              readReceipt(root, item)?.sha256 !== accepted.get(item.id)) {
            throw Error('Una fonte o scheda è cambiata. Riesegui il comando di learning.');
          }
        }
        run.phase = 'review';
      }
      run.receipts.push(...receipts);
      run.cursor = next;
      run.batches = (run.batches || 0) + 1;
      run.reviewer = null;
      persist();
    },
    cards(candidates) {
      if (run?.phase !== 'review') return [];
      const catalog = new Map(run.catalog.map(item => [item.id, item]));
      const legacyNames = new Map();
      for (const item of run.catalog) {
        const key = JSON.stringify([item.name, item.kind]);
        legacyNames.set(key, legacyNames.has(key) ? null : item);
      }
      const receipts = new Map(run.receipts.map(item => [item.id, item]));
      const root = vault(run.project);
      return candidates.flatMap(candidate => {
        const item = candidate.id
          ? catalog.get(candidate.id)
          : legacyNames.get(JSON.stringify([candidate.name, candidate.kind]));
        if (!item) return [];
        const card = readReceipt(root, item);
        return card && card.sha256 === receipts.get(item.id)?.sha256
          ? [{id: item.id, source_sha256: item.source_sha256, markdown: card.content}] : [];
      });
    },
    finish() {
      if (run?.phase !== 'review') return;
      run.phase = 'done';
      persist();
    },
  };
}

module.exports = {workflow};
