const fs = require('node:fs');
const {DatabaseSync} = require('node:sqlite');
const hook = require('../../../../src/fastskillretrieval/assets/fsr-hook.cjs');
const db = new DatabaseSync(process.argv[2], {readOnly: true});
const rows = JSON.parse(fs.readFileSync(0,'utf8'));
console.log(JSON.stringify(rows.map(q => ({clauses:hook.compoundClauses(q), base:hook.search(db,q).map(h=>h.name)}))));
db.close();
