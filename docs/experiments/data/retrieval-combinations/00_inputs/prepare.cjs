'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {performance} = require('node:perf_hooks');
const {DatabaseSync} = require('node:sqlite');
const root = process.cwd();
const lab = path.join(root, '.icm/retrieval-combinations');
const hook = require(path.join(root, 'src/fastskillretrieval/assets/fsr-hook.cjs'));
const get = file => JSON.parse(fs.readFileSync(file, 'utf8'));
const dbPath = process.env.FSR_COMBINATIONS_DB || '.icm/retrieval-it/00_baseline/fsr-extended/index/claude/registry.sqlite3';
const db = new DatabaseSync(dbPath, {readOnly: true});
const isConfirm = process.argv.includes('--confirm');
const translations = get('docs/experiments/data/it_en_translations.json');
let sets;
if (isConfirm) {
  sets = {};
  for (const line of fs.readFileSync(path.join(lab, '02_confirm/cases.tsv'), 'utf8').trim().split('\n')) {
    const [lang, kind, labels, prompt] = line.split('|');
    const groups = labels ? labels.split(';').map(group => group.split(',')) : [];
    (sets['fresh-' + lang] ??= []).push({prompt, kind, groups, expect: groups.flat()});
  }
} else {
  const it = get('scripts/hook_eval_cases_it.json').cases;
  const prior = 'docs/experiments/data/retrieval-it-recheck/02_confirm/';
  sets = {
    dev: it.filter(c => c.split === 'dev'),
    it: it.filter(c => c.split === 'holdout'),
    replay: get('scripts/hook_eval_cases_it_blind.json').cases,
    agent: get('scripts/agent_eval_cases.json').cases,
    mixed: get('scripts/hook_eval_cases.json').cases,
    'prior-it': [...get(prior+'cases.json').cases, ...get(prior+'cases2.json').cases].filter(c => c.language === 'it'),
    'prior-en': [...get(prior+'cases.json').cases, ...get(prior+'cases2.json').cases].filter(c => c.language === 'en'),
  };
}

const dataset = Object.fromEntries(Object.entries(sets).map(([set, rows]) => [set, rows.map(row => {
  const terms = hook.queryTerms(row.prompt);
  const options = [...hook.expansions(terms)];
  const started = performance.now();
  const hits = hook.search(db, row.prompt);
  const baselineMs = performance.now() - started;
  return {...row, terms, options, translation: hook.queryTerms(translations[row.prompt] || ''), baseline: hits, baselineMs};
})]));
fs.writeFileSync(path.join(lab, isConfirm ? '02_confirm/cases-prepared.json' : '00_inputs/cases.json'),
  JSON.stringify(dataset, null, 2)+'\n');
db.close();
