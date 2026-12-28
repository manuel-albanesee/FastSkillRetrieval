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

const typeOf = noun => (/agent/i.test(noun) ? 'agent' : /skill/i.test(noun) ? 'skill' : 'command');

// Two clauses {text, kind, technology, action, negated, evidence}, or [] when the division is not reliable.
// A clause without a technology of its own takes the ones of the sentence.
function split(prompt) {
  if (typeof prompt !== 'string') return [];
  const taxonomy = require('./fsr-coding-taxonomy.cjs');
  const masked = prompt.replace(taxonomy.QUOTED, span => 'q'.repeat(span.length));
  if (ALTERNATIVE.test(masked) || require('./fsr-intent.cjs').clearlyNonOperative(prompt)) return [];
  const shared = taxonomy.requestTechnologies(masked);
  const read = (text, view) => {
    const found = [...view.replace(CITED, ' ').matchAll(TYPES)].map(match => typeOf(match.groups.noun));
    const own = taxonomy.requestTechnologies(view);
    return {
      text: text.replace(/^[\s,]+|[\s,.;:!?]+$/g, ''), found, own, asks: ASKS.test(view),
      action: taxonomy.requestActivities(view), negated: NEGATED.test(view), explains: EXPLAINS.test(view),
    };
  };
  const clause = (side, evidence) => ({
    text: side.text, kind: side.found[0] ?? null, technology: side.own.length ? side.own : shared,
    action: side.action, negated: side.negated, evidence,
  });
  const accept = (left, right, leftView, rightView) => {
    const sides = [read(left, leftView), read(right, rightView)];
    if (sides.some(side => side.explains || side.found.length > 1)) return null;
    const typed = side => side.found.length === 1;
    const worded = side => side.asks && side.own.length && side.action.length;
    const positive = sides.filter(side => !side.negated);
    if (positive.length === 1) {
      return typed(positive[0]) || worded(positive[0]) ? sides.map(side => clause(side, 'type')) : null;
    }
    if (positive.length && sides.every(typed)) return sides.map(side => clause(side, 'type'));
    const [first, second] = sides;
    if (positive.length && !first.found.length && !second.found.length && sides.every(worded)
      && first.action.join() !== second.action.join()) return sides.map(side => clause(side, 'verb'));
    return null;
  };
  return divide(prompt, BOUNDARY, accept, {masked, opens: text => OPENS.test(text)}) ?? [];
}

module.exports = {divide, split};
