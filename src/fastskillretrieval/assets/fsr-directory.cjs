'use strict';
// Folder catalog at retrieval time (R03b, PR05c). Reads only `fsr_directory_facets`, the table compiled by
// init_index: no catalog file or folder is opened on a request. Card data only reorders (and, in the laboratory
// variant, extends) the selection made by the lexical and requested-type routes.
const taxonomy = require('./fsr-coding-taxonomy.cjs');

const VERSION = 'directory-1';
// Candidates the extended variant may fetch from the branch of the request.
const BRANCH_POOL = 5;

// What the request says, or null when nothing in it may activate the catalog: non operative, negated or
// alternative requests give no signal, quoted text is masked before anything is read.
function signals(prompt) {
  const text = prompt.normalize('NFKC').replace(taxonomy.QUOTED, ' literalfragment ');
  if (!taxonomy.safeToScope(text)) return null;
  return {
    text: ` ${taxonomy.words(text).join(' ')} `,
    technologies: taxonomy.requestTechnologies(text),
    activities: taxonomy.requestActivities(text),
    kind: taxonomy.requestedType(prompt),
  };
}

// An alias is a sequence of whole words. One that holds "go" needs the language to be recognised in the
// request: "go test" is also an English verb followed by a noun.
const says = (request, alias) => request.text.includes(` ${alias} `)
  && (!alias.split(' ').includes('go') || request.technologies.includes('go'));

// Dimensions a card states once.
const SINGLE = new Set(['technology', 'activity', 'kind']);

// Adds one row of the table to its card; throws when it contradicts what the card already says.
function addFact(card, {card_id: id, dimension, concept, provenance}) {
  const single = SINGLE.has(dimension);
  if (card.id !== id || (single && card[dimension] && card[dimension] !== concept)) throw new Error('incoherent');
  if (single) card[dimension] = concept;
  else if (dimension === 'exclude') card.exclude.push(concept);
  else card[provenance === 'own' ? 'own' : 'inherited'].push(concept);
}

// Facts of the cards of `names`, one card per staged name; throws when the table contradicts the index.
function readCards(db, names, sources) {
  const rows = db.prepare(`SELECT name, card_id, dimension, concept, provenance FROM fsr_directory_facets
    WHERE name IN (SELECT value FROM json_each(?))`).all(JSON.stringify(names));
  const cards = new Map();
  for (const row of rows) {
    const card = cards.get(row.name) ?? {id: row.card_id, technology: null, activity: null, kind: null,
      own: [], inherited: [], exclude: []};
    cards.set(row.name, card);
    addFact(card, row);
  }
  for (const [name, card] of cards) {
    if (card.kind !== sources[name]?.kind) throw new Error('incoherent');
  }
  return cards;
}

const NONE = {technology: false, action: false, kind: false};

// An excluded term rules a card out, and so does another technology when the card states one.
const ruledOut = (card, request) => card.exclude.some(term => request.text.includes(` ${term} `))
  || (card.technology !== null && request.technologies.length > 0 && !request.technologies.includes(card.technology));

// The technology of the card named by the request, or by an alias of its folders.
const placedIn = (card, request) => card.technology !== null
  && (request.technologies.includes(card.technology) || card.inherited.some(alias => says(request, alias)));

// Agreement of one card with the request. A repeated concept counts once (these are yes/no facts). A card
// alias names the resource, so it supports technology and action; a folder alias supports the technology only.
// Without the technology (or an alias) nothing counts: most installed resources have no card, and an action
// alone would favour the few that have one. A card without technology counts only through an alias of its
// own, and the technology named by the request does not rule it out.
function agreement(card, request) {
  if (!card || ruledOut(card, request)) return NONE;
  const own = card.own.some(alias => says(request, alias));
  const technology = own || placedIn(card, request);
  if (!technology) return NONE;
  return {technology, action: own || request.activities.includes(card.activity),
    kind: request.kind === card.kind, alias: own};
}

// Type with technology first, then technology, then action (`kind` and `action` are only ever true next to the
// technology). Equal evidence keeps the previous order.
const weight = ({technology, action, kind}) => (kind ? 4 : 0) + (technology ? 2 : 0) + (action ? 1 : 0);

// Resources of the branch of the request that the lexical search accepts for it.
function branch(db, prompt, request, search, sources) {
  const names = db.prepare(`SELECT DISTINCT name FROM fsr_directory_facets WHERE
      (dimension='technology' AND concept IN (SELECT value FROM json_each(?)))
      OR (dimension='alias' AND instr(?, ' ' || concept || ' ') > 0)`)
    .all(JSON.stringify(request.technologies), request.text).map(row => row.name);
  const cards = readCards(db, names, sources);
  // Reliable signals only: the technology together with the action or an alias of the card.
  const eligible = names.filter(name => agreement(cards.get(name), request).action);
  if (!eligible.length) return [];
  return search(db, prompt, {eligible, limit: BRANCH_POOL,
    canonical: [...request.technologies, ...request.activities]}).slice(0, BRANCH_POOL);
}

// The first result of the requested type that its own name or description supports keeps its place.
function typedFirst(db, hit, request) {
  if (!hit || !request.kind || hit.kind !== request.kind) return false;
  const row = db.prepare('SELECT f.description FROM capability_fts f JOIN capabilities c ON c.id=f.capability_id'
    + ' WHERE c.name=? LIMIT 1').get(hit.staged);
  return taxonomy.support(hit.staged, row.description, request.technologies, request.activities).total > 0;
}

// Past the name budget, the last result without evidence makes room, weak ones first. The first result and
// what only the catalog brought in are never spared.
function trimToBudget(pool, budget, {have, weightOf, strong}) {
  const spare = (hit, i) => i > 0 && have.has(hit.staged) && !weightOf(hit);
  while (pool.length > budget) {
    let out = pool.findLastIndex((hit, i) => spare(hit, i) && !strong(hit));
    if (out < 0) out = pool.findLastIndex(spare);
    pool.splice(out < 0 ? pool.length - 1 : out, 1);
  }
}

// Body restrictions of the previous selection stay; a result moved up here gets no body.
function keepRestrictions(ordered, before) {
  return ordered.map((hit, i) => {
    const was = before.get(hit.staged);
    if (was === undefined) return hit;
    return {...hit, bodySlot: hit.bodySlot ?? was, ...(i < was ? {bodyEligible: false} : {})};
  });
}

// What the catalog did to `hits`, with the evidence of each result that has a card.
function outcome(hits, result, before, cards, why) {
  const order = result.map(hit => hit.staged);
  const changed = order.length !== hits.length || order.some((id, i) => id !== hits[i].staged);
  return {
    reason: changed ? 'changed' : 'unchanged',
    hits: changed ? result : hits,
    order,
    added: order.filter(id => !before.has(id)),
    removed: [...before.keys()].filter(id => !order.includes(id)),
    evidence: order.filter(id => cards.has(id)).map(id => ({id, card: cards.get(id).id,
      ...Object.fromEntries(Object.entries(why.get(id)).filter(([, value]) => value))})),
  };
}

// `hits` are described hits in delivery order. Returns the new list and what the catalog did to the old one.
// `maxHits` is the name budget of a selection; `add` turns a search hit into a described hit.
function select(db, prompt, hits, {sources, search, strong, add, extend, maxHits}) {
  const request = signals(prompt);
  if (!request) return {reason: 'no_signal', hits};
  if (!db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fsr_directory_facets'").get()) {
    return {reason: 'no_table', hits};
  }
  const have = new Set(hits.map(hit => hit.staged));
  const found = extend ? branch(db, prompt, request, search, sources).filter(hit => !have.has(hit.name)) : [];
  // A hit that only the catalog brings in never gets its text injected.
  const pool = [...hits, ...found.map(hit => ({...add(hit), bodyEligible: false}))];
  const cards = readCards(db, pool.map(hit => hit.staged), sources);
  const why = new Map(pool.map(hit => [hit.staged, agreement(cards.get(hit.staged), request)]));
  const weightOf = hit => weight(why.get(hit.staged));
  trimToBudget(pool, Math.max(maxHits, hits.length), {have, weightOf, strong});
  const pinned = typedFirst(db, pool[0], request) ? 1 : 0;
  const ordered = [...pool.slice(0, pinned),
    ...pool.slice(pinned).sort((a, b) => weightOf(b) - weightOf(a))];
  const before = new Map(hits.map((hit, i) => [hit.staged, i]));
  return outcome(hits, keepRestrictions(ordered, before), before, cards, why);
}

module.exports = {VERSION, signals, select};
