'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const {ASSETS} = require('./support/hook-fixture.cjs');
const {evaluate, probability, clearlyNonOperative} = require(path.join(ASSETS, 'fsr-intent.cjs'));

test('AC-04 text-only versus operative requests', () => {
  const textOnly = [
    'traduci la frase "deploy the service to staging"',
    'translate the sentence "fix the failing build"',
    'non fare deploy',
    'do not deploy the service',
    'grazie',
    'quante lettere ha la parola deploy?',
    'the log says "deploy started"',
  ];
  for (const prompt of textOnly) {
    assert.equal(clearlyNonOperative(prompt), true, prompt);
    const result = evaluate(prompt);
    assert.equal(result.decision, 'suppress', prompt);
    assert.equal(result.reason, 'text_only', prompt);
    assert.equal(result.score, null, prompt);
  }
  // The same words asked as work are not suppressed by the text rules.
  const operative = [
    'deploy the service to staging',
    'fix the failing build',
    'traduci la frase "ciao" e poi deploy the service to staging',
    'do not deploy unless the tests pass',
    'non compila, correggi il build',
    'the log says "build failed"',
    'the message says "error: build failed"',
  ];
  for (const prompt of operative) assert.equal(clearlyNonOperative(prompt), false, prompt);
  for (const prompt of ['deploy the service to staging', 'fix the failing build']) {
    const result = evaluate(prompt);
    assert.equal(result.reason, 'classifier', prompt);
    assert.equal(result.decision, 'pass', prompt);
    assert.ok(result.score >= result.threshold, prompt);
  }
  // A text verb without a text object is left to the classifier.
  assert.equal(clearlyNonOperative('traduci il servizio'), false);
  assert.equal(clearlyNonOperative(''), false);
});

test('every way a non operative prompt can open is still recognized', () => {
  const textOnly = [
    'per favore non fare deploy',
    'please translate the word deploy',
    'could you translate the title',
    'senza testare',
    'il testo dice "deploy"',
    'the message contains "deploy"',
    'come si scrive la parola deploy?',
    'how many characters are in the word deploy?',
    'what does the word deploy mean',
    'was the word deploy one of the words',
    'è tutto',
    'that\u2019s all',
    '... grazie',
    ', and do not deploy',
  ];
  for (const prompt of textOnly) assert.equal(clearlyNonOperative(prompt), true, prompt);
  assert.equal(clearlyNonOperative('please deploy the service'), false);
  assert.equal(clearlyNonOperative('grazie, ora fai il deploy'), false);
});

test('the classifier suppresses below its threshold', () => {
  const model = require(path.join(ASSETS, 'fsr-intent-model.json'));
  const prompt = 'che ora è a Tokyo';
  assert.equal(clearlyNonOperative(prompt), false);
  const result = evaluate(prompt);
  assert.equal(result.reason, 'classifier');
  assert.equal(result.score, probability(prompt, model));
  assert.equal(result.decision, result.score >= model.threshold + 1e-12 ? 'pass' : 'suppress');
  assert.equal(result.decision, 'suppress');
});
