'use strict';

function predictCandidate(hit, intent, route, strong, env) {
  const result = (decision, reason) => ({id: hit.staged, decision, reason});
  if (intent.decision === 'suppress') return result('discard', 'prompt_intent');
  const ratio = hit.terms > 0 ? (hit.weighted ?? hit.matched) / Math.min(hit.terms, 12) : 0;
  if (hit.matched < 2 || ratio < 0.2) {
    // Compound retrieval also uses evidence outside the lexical match for each clause.
    return route === 'compound' ? result('name', 'compound_uncertain') : result('discard', 'weak_lexical');
  }
  if (hit.kind !== 'agent' && hit.matched >= 3 && ratio >= 0.6 && strong(hit, env)) {
    return result('body', 'strong_lexical');
  }
  return result('name', hit.kind === 'agent' ? 'agent_reference' : 'name_evidence');
}

function previewCandidates(hits, intent, route, strong, env, render) {
  const items = hits.map(hit => predictCandidate(hit, intent, route, strong, env));
  const shown = hits.filter((_, i) => items[i].decision !== 'discard');
  const bodyIds = new Set(items.filter(item => item.decision === 'body').map(item => item.id));
  return { items, shown_candidates: shown.map(hit => hit.staged), delivery: render(shown, bodyIds) };
}

module.exports = { previewCandidates };
