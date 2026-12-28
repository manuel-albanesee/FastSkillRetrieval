'use strict';
// Baseline fingerprint check. A match does not imply release readiness.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {execFileSync}=require('node:child_process');
const read=f=>JSON.parse(fs.readFileSync(f,'utf8'));
const ref=read('evidenze/replay-linux.json');
const run=read('icm-fsr/01_replay/output/replay.json');
assert.equal(run.meta.commit,execFileSync('git',['rev-parse','HEAD'],{encoding:'utf8'}).trim());
assert.equal(run.meta.commit,'a7e1d3063d35fd8d802b85e801c76ab85aec8a4a');
assert.equal(run.meta.processChecks,151);
assert.equal(run.meta.enabled,590);
assert.equal(run.rows.length,151);
assert.deepEqual(run.summary,ref.summary);
const project=rows=>rows.map(({id,lang,groups,prompt,base,intent,route,missing})=>({id,lang,groups,prompt,base,intent,route,missing}));
assert.deepEqual(project(run.rows),project(ref.rows));
console.log('Baseline 0.4.2 riprodotta. Nessuna certificazione di release.');
