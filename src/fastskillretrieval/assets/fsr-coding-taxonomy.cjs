'use strict';

const {createHash} = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const {clearlyNonOperative} = require('./fsr-intent.cjs');

const raw = fs.readFileSync(path.join(__dirname, 'fsr-coding-vocabulary.json'));
const digest = createHash('sha256').update(raw).digest('hex');
const vocabulary = JSON.parse(raw);
const kinds = {
  agent: /\b(?:subagents?|subagenti|agents?|agent[ei])\b/iu,
  skill: /\bskills?\b/iu,
  command: /\b(?:comand[oi]|commands?)\b/iu,
};
const boundary = /;\s*|,?\s+(?:e poi|and then|e|and)\s+/iu;

function words(value) {
  return value.normalize('NFKC').toLowerCase().match(/c\+\+|c#|\.net|[\p{L}\p{N}]+/gu) || [];
}

function buildMatcher(concepts) {
  const entries = Object.entries(concepts).flatMap(([concept, aliases]) => [concept, ...aliases]
    .filter(label => label !== 'go').map(label => [words(label), concept]));
  const map = new Map(entries.map(([tokens, concept]) => [tokens.join(' '), concept]));
  const longest = Math.max(...entries.map(([tokens]) => tokens.length));
  return (tokens) => {
    const matches = new Set();
    for (let index = 0; index < tokens.length;) {
      let length = Math.min(longest, tokens.length - index);
      for (; length > 0; length--) {
        const concept = map.get(tokens.slice(index, index + length).join(' '));
        if (concept) {
          matches.add(concept);
          break;
        }
      }
      index += length || 1;
    }
    return [...matches];
  };
}

const technologies = buildMatcher(vocabulary.technology);
const activities = buildMatcher(vocabulary.activity);

function clause(query) {
  const tokens = words(query);
  const tech = technologies(tokens);
  const tasks = activities(tokens);
  const types = Object.keys(kinds).filter(type => kinds[type].test(query));
  if (!tech.length || tech.length > 2 || tasks.length !== 1 || types.length > 1) return null;
  return {query, kind: types[0] ?? null, technology: tech, activity: tasks[0]};
}

function scopes(prompt) {
  if (clearlyNonOperative(prompt) || /["“”«»]|\b(?:senza|oppure|avoid|without|instead of|or)\b/iu.test(prompt)) return [];
  const parts = prompt.split(boundary);
  if (parts.length === 2) {
    const pair = parts.map(clause);
    if (pair.every(Boolean)) return pair;
  }
  if (parts.length > 2 || prompt.includes(';')) return [];
  const whole = clause(prompt);
  return whole ? [whole] : [];
}

function retrieve(db, prompt, search, maxHits) {
  const requested = scopes(prompt);
  if (!requested.length) return {status: 'fallback', reason: 'ambiguous_or_unscoped'};
  try {
    if (db.prepare('SELECT digest FROM fsr_coding_vocabulary').get()?.digest !== digest) {
      return {status: 'fallback', reason: 'stale_vocabulary'};
    }
    const eligible = db.prepare(`
      SELECT t.name FROM fsr_coding_facets t JOIN fsr_coding_facets a ON a.name=t.name
      WHERE t.facet='technology' AND t.concept IN (SELECT value FROM json_each(?))
        AND a.facet='activity' AND a.concept=? AND (? IS NULL OR t.kind=?)
      GROUP BY t.name
      HAVING count(*)=? AND max(t.evidence='name' OR a.evidence='name')=1
    `);
    const ranked = [];
    const clauses = [];
    for (const {query, technology, activity, kind} of requested) {
      const names = eligible.all(JSON.stringify(technology), activity, kind, kind, technology.length)
        .map(row => row.name);
      clauses.push({technology, activity, kind, eligible: names.length});
      const hits = names.length ? search(db, query, {
        eligible: names, canonical: [...technology, activity],
      }) : [];
      if (!hits.length) return {status: 'fallback', reason: 'no_ranked_match', clauses};
      ranked.push(hits);
    }
    // Keep the first hit for every recognized clause ahead of additional alternatives.
    const ordered = [...ranked.map(hits => hits[0]), ...ranked.flatMap(hits => hits.slice(1))];
    const seen = new Set();
    const hits = ordered.filter((hit) => {
      if (seen.has(hit.id)) return false;
      seen.add(hit.id);
      return true;
    }).slice(0, maxHits);
    return {hits, status: 'applied', vocabulary: vocabulary.version, clauses};
  } catch {
    return {status: 'fallback', reason: 'facets_unavailable'};
  }
}

module.exports = {retrieve};
