'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const {ASSETS} = require('./support/hook-fixture.cjs');
const {split} = require(path.join(ASSETS, 'fsr-clauses.cjs'));
const {compoundClauses} = require(path.join(ASSETS, 'fsr-hook.cjs'));

const brief = prompt => split(prompt).map(({kind, technology, negated}) => [kind, technology.join('+'), negated]);
const texts = prompt => split(prompt).map(clause => clause.text);

test('AC-01 two requests with a verb are two clauses', () => {
  assert.deepEqual(texts('Ask a Rust subagent to review ownership and suggest the command that runs the Rust tests.'),
    ['Ask a Rust subagent to review ownership', 'suggest the command that runs the Rust tests']);
  const [first, second] = split('Carica una skill sui container Docker e delega a un subagent la review del codice Python');
  assert.deepEqual(first, {text: 'Carica una skill sui container Docker', kind: 'skill', technology: ['docker'],
    action: [], negated: false, evidence: 'type'});
  assert.deepEqual([second.kind, second.technology, second.action], ['agent', ['python'], ['review']]);
  // Without a type, each side needs a verb and its own technology and action.
  assert.deepEqual(split('Review the Python parser and deploy the Docker image').map(c => [c.kind, c.evidence]),
    [[null, 'verb'], [null, 'verb']]);
});

test('AC-02 coordinated types share the technology of the sentence only when a clause has none', () => {
  assert.deepEqual(brief('Per il modulo Go servono un subagent per la review e il comando per la build.'),
    [['agent', 'go', false], ['command', 'go', false]]);
  assert.deepEqual(brief('A Kotlin reviewer subagent, and a skill about Docker images'),
    [['agent', 'kotlin', false], ['skill', 'docker', false]]);
  // No verb at the start, inverted order, fronted phrase.
  assert.deepEqual(brief('Per la sicurezza un agente di revisione, per la copertura il comando apposito.'),
    [['agent', '', false], ['command', '', false]]);
  assert.deepEqual(brief('Python review command first, Django reviewer subagent second.'),
    [['command', 'python', false], ['agent', 'django', false]]);
  assert.deepEqual(brief('Have a subagent check the TypeScript changes after running the coverage command'),
    [['agent', 'typescript', false], ['command', 'typescript', false]]);
  assert.deepEqual(brief('Cercami sia l’agente per la build Kotlin sia la skill sulle coroutine'),
    [['agent', 'kotlin', false], ['skill', 'kotlin', false]]);
  // Two commands are still two actions.
  assert.deepEqual(brief('I need a command for the React tests and a command for the React build'),
    [['command', 'react', false], ['command', 'react', false]]);
});

test('AC-03 one action is never divided', () => {
  for (const prompt of [
    'Ask a subagent to review and test the parser',
    'Use a command for the Python and Django tests',
    'Chiedi un subagent oppure un comando per la review Python',
    'Use a skill or a command for the changelog',
    'Carica una skill per i test e spiega l’output del comando',
    'Ask the Go subagent to review the diff and explain what the command does',
    'Mi serve una skill su Kafka e voglio sapere che cosa fa il comando seek',
    'Delega la review al subagent e riassumi il risultato del comando',
    'Compare our agents and commands across projects',
    'Rename the variable called "use the agent and the command" in the fixture',
    'Translate "ask a subagent and run the command" into Italian',
    'Use the command line and the agent loop documentation',
    'Mi serve una skill su Redis e voglio capire che cosa fa il comando EXPIRE',
    'Find a skill about Git and I want to understand what the command rebases',
    'Carica una skill per le query e le migrazioni',
    'Review the parser and test it',
  ]) assert.deepEqual(split(prompt), [], prompt);
});

test('AC-04 a negated clause is marked and quotes stay whole', () => {
  assert.deepEqual(brief('Use the Go test command, do not use a subagent'),
    [['command', 'go', false], ['agent', 'go', true]]);
  assert.deepEqual(brief('Carica la skill Docker e non lanciare il comando di build'),
    [['skill', 'docker', false], ['command', 'docker', true]]);
  assert.deepEqual(texts('Ask a subagent about "a; b and the command" and use the test command'),
    ['Ask a subagent about "a; b and the command"', 'use the test command']);
});

test('the optional Python path keeps its contract', () => {
  const clauses = compoundClauses('Delegate the review to a Rust subagent and find the command for the Rust build');
  assert.deepEqual(clauses.map(c => [c.kind, c.query]), [
    ['agent', 'Delegate the review to a Rust subagent'], ['command', 'find the command for the Rust build']]);
  assert.ok(clauses[0].terms.includes('rust'));
  assert.deepEqual(Object.keys(clauses[0]), ['query', 'kind', 'terms']);
  assert.deepEqual(compoundClauses('Usa un comando; chiedi a un agente la revisione').map(c => c.kind),
    ['command', 'agent']);
  // Still only verb-initial, two different types, no quotes.
  for (const prompt of [
    'For Go I need a subagent and the command',
    'Use the build command and use the test command',
    'Ask a subagent and use the "test" command',
    'Ask a subagent, plus use the test command',
  ]) assert.deepEqual(compoundClauses(prompt), [], prompt);
});
