'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const {ASSETS, tempHome, buildIndex, openIndex, addFacets} = require('./support/hook-fixture.cjs');
const {search} = require(path.join(ASSETS, 'fsr-hook.cjs'));
const {retrieve, compoundScopes, partialFallback} = require(path.join(ASSETS, 'fsr-coding-taxonomy.cjs'));

const FACETS = [
  ['technology', 'go', 'go-review', 'skill', 'name'],
  ['activity', 'review', 'go-review', 'skill', 'name'],
];
const fallbackOptions = {isStrong: () => true, limit: 3, agentSlots: 2, bodyLimit: 2};

function indexWith(t, digest, facets = true) {
  const file = buildIndex(tempHome(t), [{name: 'go-review', text: 'review golang go service code'}]);
  if (facets) addFacets(file, FACETS, digest);
  return openIndex(t, file);
}

test('AC-05 go verb and stale vocabulary', t => {
  const db = indexWith(t);
  // "golang" opens the Go scope.
  const applied = retrieve(db, 'review the golang service code', search, 5);
  assert.equal(applied.status, 'applied');
  assert.deepEqual(applied.clauses, [{technology: ['go'], activity: 'review', kind: null, eligible: 1}]);
  assert.deepEqual(applied.hits.map(h => h.name), ['go-review']);
  // The English verb "go" does not.
  const verb = 'go and review the service code';
  assert.deepEqual(retrieve(db, verb, search, 5), {status: 'fallback', reason: 'ambiguous_or_unscoped'});
  assert.equal(partialFallback(db, 'go over the service code', [], search, fallbackOptions), null);
  assert.equal(partialFallback(db, 'golang service code', [], search, fallbackOptions).technology, 'go');

  // An index built from another vocabulary is not scoped.
  const stale = indexWith(t, '0'.repeat(64));
  assert.deepEqual(retrieve(stale, 'review the golang service code', search, 5),
    {status: 'fallback', reason: 'stale_vocabulary'});
  assert.deepEqual(compoundScopes(stale, 'review the golang service code',
    [{query: 'review the golang service code', kind: 'skill'}]),
  {status: 'fallback', reason: 'stale_vocabulary'});
  assert.equal(partialFallback(stale, 'golang service code', [], search, fallbackOptions), null);

  // Nor is an index without the facet tables.
  assert.deepEqual(retrieve(indexWith(t, undefined, false), 'review the golang service code', search, 5),
    {status: 'fallback', reason: 'facets_unavailable'});
});
