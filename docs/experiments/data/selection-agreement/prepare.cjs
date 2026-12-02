'use strict';
const fs = require('node:fs');
const {DatabaseSync} = require('node:sqlite');
const hook = require('../../../../src/fastskillretrieval/assets/fsr-hook.cjs');
const db = new DatabaseSync(process.argv[2], {readOnly: true});
const rows = JSON.parse(fs.readFileSync(0, 'utf8'));
for (const row of rows) {
  row.terms = hook.queryTerms(row.prompt);
  row.options = [...hook.expansions(row.terms)];
  row.baseline = hook.search(db, row.prompt);
}
db.close();
process.stdout.write(JSON.stringify(rows));
