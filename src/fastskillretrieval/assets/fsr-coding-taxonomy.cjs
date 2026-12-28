'use strict';

const fs = require('node:fs');
const path = require('node:path');
const {clearlyNonOperative} = require('./fsr-intent.cjs');

const raw = fs.readFileSync(path.join(__dirname, 'fsr-coding-vocabulary.json'));
let digest;
// Hashed on first use: loading node:crypto costs milliseconds and most requests never scope by facet.
const vocabularyDigest = () => digest ??= require('node:crypto').createHash('sha256').update(raw).digest('hex');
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

function facets(query) {
  const tokens = words(query);
  return {tech: technologies(tokens), tasks: activities(tokens),
    types: Object.keys(kinds).filter(type => kinds[type].test(query))};
}

function clause(query) {
  const {tech, tasks, types} = facets(query);
  if (!tech.length || tech.length > 2 || tasks.length !== 1 || types.length > 1) return null;
  return {query, kind: types[0] ?? null, technology: tech, activity: tasks[0]};
}

function safeToScope(prompt) {
  return !clearlyNonOperative(prompt)
    && !/["“”«»]|\b(?:senza|oppure|avoid|without|instead of|or)\b/iu.test(prompt);
}

function scopes(prompt) {
  if (!safeToScope(prompt)) return [];
  const parts = prompt.split(boundary);
  if (parts.length === 2) {
    const pair = parts.map(clause);
    if (pair.every(Boolean)) return pair;
  }
  if (parts.length > 2 || prompt.includes(';')) return [];
  const whole = clause(prompt);
  return whole ? [whole] : [];
}

function matchScopes(db, requested) {
  if (!requested.some(Boolean)) return {status: 'fallback', reason: 'ambiguous_or_unscoped'};
  try {
    if (db.prepare('SELECT digest FROM fsr_coding_vocabulary').get()?.digest !== vocabularyDigest()) {
      return {status: 'fallback', reason: 'stale_vocabulary'};
    }
    const eligible = db.prepare(`
      SELECT t.name FROM fsr_coding_facets t JOIN fsr_coding_facets a ON a.name=t.name
      WHERE t.facet='technology' AND t.concept IN (SELECT value FROM json_each(?))
        AND a.facet='activity' AND a.concept=? AND (? IS NULL OR t.kind=?)
      GROUP BY t.name
      HAVING count(*)=? AND max(t.evidence='name' OR a.evidence='name')=1
    `);
    const matches = requested.map((scope) => {
      if (!scope) return null;
      const {technology, activity, kind} = scope;
      const names = eligible.all(JSON.stringify(technology), activity, kind, kind, technology.length)
        .map(row => row.name);
      return {...scope, names};
    });
    return {matches, vocabulary: vocabulary.version};
  } catch {
    return {status: 'fallback', reason: 'facets_unavailable'};
  }
}

function retrieve(db, prompt, search, maxHits) {
  const plan = matchScopes(db, scopes(prompt));
  if (!plan.matches) return plan;
  const ranked = [];
  const clauses = [];
  for (const {query, technology, activity, kind, names} of plan.matches) {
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
  return {hits, status: 'applied', vocabulary: plan.vocabulary, clauses};
}

// Only used after ambiguous_or_unscoped on the lexical route.
function partialFallback(db, prompt, globalHits, search, {isStrong, limit, agentSlots, bodyLimit}) {
  if (!safeToScope(prompt) || boundary.test(prompt)) return null;
  const {tech, tasks, types} = facets(prompt);
  if (tech.length !== 1 || tasks.length || types.length > 1) return null;
  if (db.prepare('SELECT digest FROM fsr_coding_vocabulary').get()?.digest !== vocabularyDigest()) return null;
  const technology = tech[0], kind = types[0] ?? null;
  const rows = db.prepare(`
    SELECT name, evidence FROM fsr_coding_facets
    WHERE facet='technology' AND concept=? AND (? IS NULL OR kind=?)`).all(technology, kind, kind);
  const tags = new Map(rows.map(row => [row.name, row.evidence]));
  const scoped = tags.size ? search(db, prompt, {eligible: [...tags.keys()], canonical: tech}) : [];
  const pool = new Map([...globalHits, ...scoped].map(hit => [hit.id, hit]));
  const eligible = [...pool.values()].filter(hit => {
    // All staged capabilities are skills in the underlying registry. Prefixes retain their actual type.
    const stagedKind = hit.name.startsWith('agent--') ? 'agent'
      : hit.name.startsWith('cmd--') ? 'command' : 'skill';
    return (!kind || kind === stagedKind) && (tags.has(hit.name) || (hit.literal > 0 && isStrong(hit)));
  });
  eligible.sort((a, b) => Number(tags.has(b.name)) - Number(tags.has(a.name))
    || a.score - b.score || a.name.localeCompare(b.name));
  const hits = eligible.slice(0, limit);
  const isAgent = hit => hit.name.startsWith('agent--');
  const reserve = Math.max(0, agentSlots - hits.filter(isAgent).length);
  hits.push(...eligible.slice(limit).filter(isAgent).slice(0, reserve));
  const originalBodies = new Set(globalHits.slice(0, bodyLimit).filter(isStrong).map(hit => hit.id));
  const items = hits.map(hit => ({
    id: hit.name, evidence: tags.get(hit.name) ?? 'lexical',
    bodyEligible: tags.get(hit.name) === 'name' || originalBodies.has(hit.id),
  }));
  return {hits, technology, kind, items};
}

// ---- Requested resource type ----------------------------------------------------------------------------------
// A type counts only as the object of a request ("ask the X subagent", "mi serve un comando"), singular, never
// when it is merely mentioned, explained, quoted, negated or a generic plural.
// Letters and digits of the lowercased request; narrower than \p{L}, which is slow to compile here.
const WORD = 'a-z0-9à-öø-ÿ';
const DETERMINER = "(?:(?:a|an|the|this|that|one|some|another|your|my|our|its|un|uno|una|un['’]|il|lo|la|l['’]|al"
  + "|alla|all['’]|allo|ad un|a un|quel|quella|quell['’]|questo|quest['’]|qualche)(?:\\s+|(?<=['’])))";
// Words that end a noun phrase, so that "the output of the command" does not ask for a command.
const PHRASE_BREAK = 'of|from|in|on|for|to|about|with|without|and|or|but|that|which|how|why|what|whether|does|is|do'
  + '|a|an|the|output|name|help|error|bug|list|label|word|log|result|di|del|della|dei|delle|degli|da|dal|per|con|su'
  + '|sul|sulla|e|o|oppure|ma|che|come|perch[eé]|cosa|fa|fanno|un|una|il|lo|la|nome|risultato|problema|spiegazione';
const modifiers = max => `(?:(?!(?:${PHRASE_BREAK})(?![${WORD}]))[${WORD}.+#-]+\\s+){0,${max}}?`;
// The noun must not be the first half of another one ("command line", "agent loop").
const TYPE_NOUN = `(?<noun>sub-?agent[e]?|agent[e]?|skill|command|comando)(?![${WORD}_-])`
  + '(?!\\s+(?:output|line|names?|list|results?|syntax|history|palette|loop|framework|flags?|options?)\\b)';
const NOT_ASKING = "(?<!(?:how to|how do i|come si|come|to explain|a cosa|non|don['’]t|do not|not|never|without"
  + '|senza|evita di) )';
const VERB = `(?:chiedi|chiedere|delega[${WORD}]*|affida[${WORD}]*|assegna[${WORD}]*|usa|usare|usami|utilizza[${WORD}]*`
  + `|trova[${WORD}]*|cerco|cerca|cercami|mi serve|ci serve|serve(?= un)|servirebbe|ho bisogno di|vorrei|voglio`
  + `|suggerisci[${WORD}]*|indicami|consiglia[${WORD}]*|carica|lancia|invoca|seleziona|scegli|dammi|ask|delegate|use`
  + `|find|load|suggest|recommend|pick|select|invoke|launch|get me|give me|i need|we need|need|i want|looking for`
  + `|let|(?<=(?:^|[.;:!?,]\\s|please ))have)`;
const REQUEST_PATTERNS = [
  `${NOT_ASKING}(?<![${WORD}])${VERB}\\s+(?:(?:me|us)\\s+)?${DETERMINER}${modifiers(3)}${TYPE_NOUN}`,
  // "delegate the review to a subagent", "affida la verifica a un agente"
  `${NOT_ASKING}(?<![${WORD}])(?:delega[${WORD}]*|affida[${WORD}]*|assegna[${WORD}]*|delegate|assign|hand)\\s+`
    + `(?:[${WORD}'’-]+\\s+){1,8}?(?:to|a|ad|al|alla|allo)\\s+${DETERMINER}?${modifiers(3)}${TYPE_NOUN}`,
  `(?<![${WORD}])(?:which|what|quale|qual(?:\\s+è|['’]è)?|che(?= (?:sub-?agent|agent|skill|comando)))\\s+`
    + `${DETERMINER}?${modifiers(2)}${TYPE_NOUN}`,
];
// A second type joined to the request ("a skill and a command", "use X or a command").
const JOINED = `(?:(?<![${WORD}])(?:and|or|e|o|oppure)\\s+|,\\s*)${DETERMINER}${modifiers(2)}${TYPE_NOUN}`;

// Same quoted spans as fsr-intent.cjs: a type named inside them is cited, not requested.
const QUOTED = /```[\s\S]*?```|`[^`\n]*`|«[^»]*»|“[^”]*”|"[^"\n]*"|(?<![\p{L}\p{N}_])'[^'\n]+'(?![\p{L}\p{N}_])/gu;

const typeOf = noun => (noun.includes('agent') ? 'agent' : noun === 'skill' ? 'skill' : 'command');

// 'agent', 'skill' or 'command' when the request asks for exactly one of them, else null.
function requestedType(prompt) {
  // Most prompts name no type: leave before compiling the patterns.
  if (!/agent|skill|comm?and/iu.test(prompt) || clearlyNonOperative(prompt)) return null;
  const text = prompt.normalize('NFKC').replace(QUOTED, ' literalfragment ').replace(/\s+/gu, ' ').toLowerCase();
  const matches = source => [...text.matchAll(new RegExp(source, 'gu'))].map(match => typeOf(match.groups.noun));
  const found = new Set(REQUEST_PATTERNS.flatMap(matches));
  if (!found.size) return null;
  for (const type of matches(JOINED)) found.add(type);
  return found.size === 1 ? [...found][0] : null;
}

// "go" is the language only next to something technical: the English verb is far more common.
const GO_TERMS = /(?<![\p{L}\p{N}])(?:goroutines?|golang|gofmt|godoc|go vet|go\.(?:mod|sum|work))(?![\p{L}\p{N}])/iu;
const GO_AFTER = /(?<![\p{L}\p{N}])(?:modul[eo]|codice|code|package|pacchetto|compiler|compilatore|sub-?agent[e]?|agent[e]?|command|comando|skill|reviewer|project|progetto|service|servizio)\s+(go)(?![\p{L}\p{N}])(?!\s+(?:through|ahead|over|back|on|and|to|into|with|for|straight)\b)/giu;
// Capitalised and not opening a sentence, where "Go build ..." would be the verb.
const GO_BEFORE = /(?<!^|[.!?;:]\s*)(?<![\p{L}\p{N}])(Go)\s+(?=(?:modules?|code|package|compile|compiler|build|vet|test|tests|subagent|agent|command|skill|reviewer|project|services?|files?)(?![\p{L}\p{N}]))/gu;

function goContext(text) {
  // Every pattern needs those two letters; without them none has to be compiled.
  return /go/i.test(text) && (GO_TERMS.test(text) || [...text.matchAll(GO_AFTER)].some(match => match[1] === 'Go')
    || [...text.matchAll(GO_BEFORE)].length > 0);
}

function requestTechnologies(prompt) {
  const found = technologies(words(prompt));
  if (!found.includes('go') && goContext(prompt)) found.push('go');
  return found;
}

const requestActivities = prompt => activities(words(prompt));

const SCOPE_END = /\b(?:not|except|unlike|excluding|non supporta|tranne)\b/iu;

// How well a candidate supports the request, on technology and action: the title counts twice the text.
function support(name, description, tech, tasks) {
  const title = words(name.replace(/^(?:agent|cmd)--/, '').split('--')[0].replace(/[-_.]+/g, ' '));
  const named = technologies(title).concat(title.includes('go') ? ['go'] : []);
  // A title about another technology is not supported by a shared action.
  if (tech.length && named.length && !named.some(concept => tech.includes(concept))) {
    return {technology: 0, action: 0, total: 0};
  }
  const lead = description.slice(0, 400).split(SCOPE_END)[0];
  const rank = (wanted, inTitle, inText) => (wanted.some(c => inTitle.includes(c)) ? 2
    : wanted.some(c => inText.includes(c)) ? 1 : 0);
  const technology = rank(tech, named,
    technologies(words(lead)).concat(/\bGo\b/u.test(lead) ? ['go'] : []));
  const action = rank(tasks, activities(title), activities(words(lead)));
  return {technology, action, total: technology + action};
}

// Candidates of the requested kind ranked among the restricted search and the current selection.
const TYPED_POOL = 10;

// Evidence strong enough to show a resource whose lexical score misses the cuts: technology and action are both
// supported, or the title names one of them.
const admissible = ({technology, action}) => (technology > 0 && action > 0) || technology === 2 || action === 2;

// Resources of the kind: the table and sources.json must agree on one before its type is trusted.
const ofKind = (db, kind, kindOf) => new Set(db.prepare('SELECT name FROM fsr_resource_types WHERE kind=?')
  .all(kind).map(row => row.name).filter(name => kindOf(name) === kind));

// What the name and description of a hit support of the technology and action the request asks for.
function evidenceFor(db, prompt) {
  const tech = requestTechnologies(prompt), tasks = activities(words(prompt));
  const text = db.prepare('SELECT description FROM capability_fts WHERE capability_id=?');
  return hit => support(hit.name, text.get(hit.id)?.description || '', tech, tasks);
}

// The restricted search, the current hits of the type and the well supported hits under the cuts.
function typedPool(db, prompt, current, search, typed, evidence) {
  const scoped = search(db, prompt, {eligible: [...typed], limit: TYPED_POOL});
  const pool = new Map([...current.filter(hit => typed.has(hit.name)), ...scoped].map(hit => [hit.name, hit]));
  // Only name and description count, and only the first resource of the result can come from here.
  for (const hit of search(db, prompt, {eligible: [...typed], limit: TYPED_POOL, anyScore: true})) {
    if (!pool.has(hit.name) && admissible(evidence(hit))) pool.set(hit.name, hit);
  }
  return [...pool.values()];
}

// The hit with the most evidence, then BM25 and name; undefined when none has any.
function bestSupported(pool, evidence) {
  const [best] = pool
    .map(hit => ({hit, ...evidence(hit)}))
    .filter(item => item.total > 0)
    .sort((a, b) => b.total - a.total || b.technology - a.technology || a.hit.score - b.hit.score
      || a.hit.name.localeCompare(b.hit.name));
  return best;
}

// `current` without `best`; when it was not there, the weakest hit of another type makes room for it.
function makeRoom(current, best, typed) {
  const rest = current.filter(hit => hit.name !== best.name);
  if (current.length && rest.length === current.length) {
    const other = rest.findLastIndex(hit => !typed.has(hit.name));
    rest.splice(other < 0 ? rest.length - 1 : other, 1);
  }
  return rest;
}

// Puts the best supported resource of the requested type first, in place of the weakest hit of another type;
// an empty selection gets that resource alone. `current` are search hits; returns null when nothing changes.
// Throws on an index without the type table.
function selectType(db, prompt, current, search, kindOf) {
  const kind = requestedType(prompt);
  if (!kind) return null;
  const typed = ofKind(db, kind, kindOf);
  if (!typed.size) return null;
  const evidence = evidenceFor(db, prompt);
  const best = bestSupported(typedPool(db, prompt, current, search, typed, evidence), evidence);
  if (!best || current[0]?.name === best.hit.name) return null;
  // Disagreeing evidence: the first hit covers the technology and the typed one only the action.
  if (!best.technology && current.length && evidence(current[0]).technology) return null;
  return {kind, hits: [best.hit, ...makeRoom(current, best.hit, typed)]};
}

function compoundScopes(db, prompt, clauses) {
  if (!safeToScope(prompt)) return {status: 'fallback', reason: 'ambiguous_or_unscoped'};
  return matchScopes(db, clauses.map(({query, kind}) => {
    const scope = clause(query);
    return scope ? {...scope, kind} : null;
  }));
}

module.exports = {retrieve, compoundScopes, partialFallback, requestedType, requestTechnologies, selectType,
  requestActivities, safeToScope, support, admissible, words, QUOTED};
