'use strict';
// A request with two actions (R04). `divide` is the one clause division, used by the lexical route (`split`,
// `select`) and by the optional Python route (compoundClauses in fsr-hook.cjs). Codex also installs this
// file, so the coding modules are loaded only when `split` or `select` run.

// The first accepted [left, right] cut of `prompt` at a `boundary`, preferring a right part that `opens` a
// request, else the last accepted one. Boundaries are read on `masked` (same length, quoted spans blanked).
function divide(prompt, boundary, accept, {masked = prompt, opens = () => true} = {}) {
  let last = null;
  for (const match of masked.matchAll(boundary)) {
    const start = match.index + match[0].length;
    const pair = accept(prompt.slice(0, match.index), prompt.slice(start), masked.slice(0, match.index),
      masked.slice(start));
    if (!pair) continue;
    if (opens(masked.slice(start))) return pair;
    last = pair;
  }
  return last;
}

const WORD = 'a-z0-9à-öø-ÿ';
const BOUNDARY = new RegExp('\\s*[;.!?:]\\s+|,?\\s+(?:e poi|and then|e anche|and also|as well as|together with'
  + '|along with|but also|ma anche|nonché|sia|in più|insieme a|e|and|poi|then|plus|più|mentre|while|whereas|also|after|dopo)\\s+|,\\s+', 'giu');
// Singular only: "our agents and commands" asks for nothing.
const NOUN = `(?<![${WORD}_-])(?<noun>sub-?agente?|agente?|skill|command|comando)(?![${WORD}_-])`
  + '(?!\\s+(?:output|line|names?|list|results?|syntax|history|palette|loop|framework|flags?|options?)\\b)';
const TYPES = new RegExp(NOUN, 'giu');
// The command in "the output of the command" is not asked for.
const CITED = new RegExp('(?:output|result|name|help|error|log|list|risultato|nome|errore|elenco|uscita)\\s+'
  + `(?:of|from|del|dello|della|di|dal)\\s+(?:(?:the|a|un)\\s+)?${NOUN}`, 'giu');
const FILLER = '^[\\s,]*(?:(?:e|and|ma|but|poi|then|also|anche|infine|finally|please|per favore)\\s+)*';
const VERB = 'ask|delegate|use|find|load|suggest|recommend|pick|select|invoke|launch|get|give|run|review|deploy'
  + '|build|test|fix|check|chiedi|chiedere|delega\\w*|affida\\w*|assegna\\w*|usa|usare|utilizza\\w*|trova\\w*'
  + '|cerca\\w*|suggerisci\\w*|indicami|proponi|consiglia\\w*|carica\\w*|lancia\\w*|invoca\\w*|seleziona|scegli'
  + '|dammi|fai|revisiona\\w*|rivedi\\w*|compila\\w*|testa|distribuisci|pubblica\\w*|correggi\\w*|esegui\\w*';
const OPENS = new RegExp(`${FILLER}(?:(?:${VERB})(?![${WORD}])|(?:a|an|the|un|uno|una|il|lo|la)\\s)`, 'iu');
const ASKS = new RegExp(`${FILLER}(?:${VERB})(?![${WORD}])`, 'iu');
const NEGATED = new RegExp(`${FILLER}(?:non|do not|don['’]t|never|without|avoid|senza|evita(?: di)?)\\s+`
  + `(?:(?:${VERB}|using|asking|running|loading|delegating|toccare|touching)(?![${WORD}]))`, 'iu');
// An explanation of a resource is not a second action.
const EXPLAINS = new RegExp(`${FILLER}(?:spiega\\w*|explain|describe|descrivi\\w*|summari[sz]e|riassumi\\w*`
  + '|dimmi|tell me|(?:voglio|vorrei) (?:sapere|capire)'
  + '|i want to (?:know|understand))(?![a-z])', 'iu');
const ALTERNATIVE = new RegExp('\\b(?:oppure|either|alternativa|alternatively|instead of|invece di|rather than)\\b'
  + `|\\s(?:o|or)\\s+(?:(?:un|uno|una|il|lo|la|a|an|the)\\s+)?(?:[${WORD}+#.-]+\\s+){0,2}?${NOUN}`, 'iu');

const GO = new RegExp(`(?<!^|[.!?;:,]\\s*)(?<![${WORD}])Go(?![${WORD}])`, 'u');

const typeOf = noun => (/agent/i.test(noun) ? 'agent' : /skill/i.test(noun) ? 'skill' : 'command');

// The technologies a masked text names. Inside a request for a resource, a capitalised "Go" that opens no
// sentence is the language.
function technologiesIn(taxonomy, view) {
  const found = taxonomy.requestTechnologies(view);
  if (!found.includes('go') && GO.test(view)) found.push('go');
  return found;
}

// What one side of a cut says; `view` is its masked text.
function readSide(taxonomy, text, view) {
  return {
    text: text.replace(/^[\s,]+|[\s,.;:!?]+$/g, ''),
    found: [...view.replace(CITED, ' ').matchAll(TYPES)].map(match => typeOf(match.groups.noun)),
    own: technologiesIn(taxonomy, view), asks: ASKS.test(view),
    action: taxonomy.requestActivities(view), negated: NEGATED.test(view), explains: EXPLAINS.test(view),
  };
}

// A side names its resource by type, or asks for work by a verb with its own technology and action.
const typed = side => side.found.length === 1;
const worded = side => side.asks && side.own.length && side.action.length;
// Two different jobs, neither of them naming a type.
const verbsDiffer = ([first, second]) => !first.found.length && !second.found.length
  && worded(first) && worded(second) && first.action.join() !== second.action.join();

// What makes two sides two requests: 'type', 'verb', or null when the division is not reliable.
function evidenceOf(sides) {
  if (sides.some(side => side.explains || side.found.length > 1)) return null;
  const positive = sides.filter(side => !side.negated);
  if (positive.length === 1) return typed(positive[0]) || worded(positive[0]) ? 'type' : null;
  if (!positive.length) return null;
  if (sides.every(typed)) return 'type';
  return verbsDiffer(sides) ? 'verb' : null;
}

// Two clauses {text, kind, technology, action, negated, evidence}, or [] when the division is not reliable.
// A clause without a technology of its own takes the ones of the sentence.
function split(prompt) {
  if (typeof prompt !== 'string') return [];
  const taxonomy = require('./fsr-coding-taxonomy.cjs');
  const masked = prompt.replace(taxonomy.QUOTED, span => 'q'.repeat(span.length));
  if (ALTERNATIVE.test(masked)) return [];
  const shared = technologiesIn(taxonomy, masked);
  const clause = (side, evidence) => ({
    text: side.text, kind: side.found[0] ?? null, technology: side.own.length ? side.own : shared,
    action: side.action, negated: side.negated, evidence,
  });
  const accept = (left, right, leftView, rightView) => {
    const sides = [readSide(taxonomy, left, leftView), readSide(taxonomy, right, rightView)];
    const evidence = evidenceOf(sides);
    return evidence && sides.map(side => clause(side, evidence));
  };
  const clauses = divide(prompt, BOUNDARY, accept, {masked, opens: text => OPENS.test(text)}) ?? [];
  // Checked last: its patterns are slow to compile and a request with one action has no use for them here.
  return clauses.length && require('./fsr-intent.cjs').clearlyNonOperative(prompt) ? [] : clauses;
}

// Candidates ranked for each clause before the global cuts.
const CLAUSE_POOL = 10;

// A variant of a resource (ecc- copy, plugin copy) is the same answer.
const family = name => name.replace(/^(?:agent|cmd)--/, '').split('--')[0].replace(/^ecc-/, '')
  + (name.startsWith('agent--') ? ':agent' : name.startsWith('cmd--') ? ':command' : ':skill');

// Words of the title that the clause says, singular or plural.
function titleWords(name, said) {
  const title = name.replace(/^(?:agent|cmd)--/, '').split('--')[0].split(/[-_.]+/);
  return title.filter(word => word.length > 2 && (said.has(word) || said.has(`${word}s`)
    || (word.endsWith('s') && said.has(word.slice(0, -1))))).length;
}

// Best first: technology and action evidence, then title words, BM25 and name.
const byEvidence = (a, b) => b.evidence.total - a.evidence.total || b.evidence.technology - a.evidence.technology
  || b.title - a.title || a.hit.score - b.hit.score || a.hit.name.localeCompare(b.hit.name);

// The candidates of one clause, best first: technology and action evidence, then title words, BM25 and name. A
// candidate under the ordinary cuts needs the evidence of the typed selection (R03).
function candidates(db, clause, {search, kindOf}) {
  const taxonomy = require('./fsr-coding-taxonomy.cjs');
  const options = {canonical: [...clause.technology, ...clause.action]};
  if (clause.kind) {
    options.eligible = db.prepare('SELECT name FROM fsr_resource_types WHERE kind=?').all(clause.kind)
      .map(row => row.name).filter(name => kindOf(name) === clause.kind);
    if (!options.eligible.length) return [];
  }
  const passing = new Set(search(db, clause.text, options).map(hit => hit.name));
  const description = db.prepare('SELECT description FROM capability_fts WHERE capability_id=?');
  // The type noun is not a title word: every "skill-..." would match "a skill".
  const said = new Set([...taxonomy.words(clause.text), ...options.canonical]
    .filter(word => !/^(?:sub-?)?(?:agent[ei]?|skills?|commands?|comand[oi])$/.test(word)));
  const wanted = clause.technology.length || clause.action.length;
  return search(db, clause.text, {...options, limit: CLAUSE_POOL, anyScore: true}).slice(0, CLAUSE_POOL)
    .map(hit => ({hit, passes: passing.has(hit.name), title: titleWords(hit.name, said), evidence: taxonomy.support(
      hit.name, description.get(hit.id)?.description || '', clause.technology, clause.action)}))
    .filter(({passes, evidence}) => (passes && (!wanted || evidence.total > 0)) || taxonomy.admissible(evidence))
    .sort(byEvidence);
}

// The first eligible candidate of each clause, never the same resource twice.
function pick(pools) {
  const taken = new Set();
  return pools.map(pool => {
    const item = pool.find(({hit}) => !taken.has(family(hit.name)));
    if (item) taken.add(family(item.hit.name));
    return item;
  }).filter(Boolean);
}

// `current` are described hits in delivery order. Puts one resource per clause first; null when no clause has one. Throws on an index without the type table.
function select(db, clauses, current, {search, kindOf, add}) {
  const pools = clauses.map(clause => candidates(db, clause, {search, kindOf}));
  const items = pick(pools);
  if (!items.length) return null;
  const before = new Map(current.map((hit, i) => [hit.staged, {...hit, bodySlot: hit.bodySlot ?? i}]));
  const picks = items.map(({hit, passes}, slot) => {
    const old = before.get(hit.name);
    // Past the ordinary cuts of its own clause it is like a single request; else it keeps what it had.
    if (passes) return {...add(hit), bodySlot: slot};
    return old ? {...old, bodySlot: slot} : {...add(hit), bodyEligible: false, bodySlot: slot};
  });
  const chosen = new Set(picks.map(hit => hit.staged));
  // Both actions covered: no alternatives. Otherwise the rest of the selection follows, within its name budget.
  const rest = picks.length === clauses.length ? []
    : [...before.values()].filter(hit => !chosen.has(hit.staged))
      .map(hit => ({...hit, bodySlot: hit.bodySlot + picks.length}));
  const hits = [...picks, ...rest].slice(0, Math.max(current.length, picks.length));
  const order = hits.map(hit => hit.staged);
  return {hits, kinds: clauses.map(clause => clause.kind), order, added: order.filter(name => !before.has(name)),
    removed: [...before.keys()].filter(name => !order.includes(name))};
}

module.exports = {divide, split, select};
