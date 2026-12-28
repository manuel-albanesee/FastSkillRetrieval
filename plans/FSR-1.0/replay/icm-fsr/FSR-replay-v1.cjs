'use strict';
// Run from the FSR repository root. Read only the rebuilt test fixture.
// node FSR-replay-v1.cjs [--process] > replay.json
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {spawnSync, execFileSync} = require('node:child_process');
const {DatabaseSync} = require('node:sqlite');
const root = process.cwd();
const home = path.resolve('.icm/retrieval-it/00_baseline/fsr-extended');
const entry = path.resolve('src/fastskillretrieval/assets/fsr-hook.cjs');
const hook = require(entry);
const db = new DatabaseSync(path.join(home,'index/claude/registry.sqlite3'), {readOnly:true});
const names = new Set(db.prepare("SELECT name FROM capabilities WHERE status='enabled'").all().map(r=>r.name));
assert.equal(names.size,590,'Expected the pinned extended fixture');
const files = ['retrieval-combinations/02_confirm/cases','selection-agreement/confirmation',
  'selection-agreement/compound','technology-agreement/cases','technology-agreement/taxonomy'];
const rows=[], seen=new Set();
for(const file of files) {
  const lines=fs.readFileSync('docs/experiments/data/'+file+'.tsv','utf8').trim().split(/\r?\n/);
  for (const [i,line] of lines.entries()) {
    const cols=line.split('|');
    assert.equal(cols.length,file.startsWith('technology-')?3:4);
    const lang=cols[0], prompt=cols.at(-1), target=cols.at(-2);
    assert(['en','it'].includes(lang) && prompt);
    const groups=target?target.split(';').map(g=>g.split(',')):[];
    const key=lang+' '+prompt.trim().toLowerCase().replace(/\s+/g,' ');
    assert(!seen.has(key),'Duplicate prompt '+key);
    seen.add(key);
    rows.push({id:file+':'+(i+1),lang,prompt,groups,missing:groups.filter(g=>!g.some(n=>names.has(n)))});
  }
}
delete process.env.FSR_EXPAND_MAX_DF;
const base={FSR_HOME:home,FSR_LEARNING_MODE:'off'};
const timings=[];
const sources=JSON.parse(fs.readFileSync(path.join(home,'index/claude/sources.json'),'utf8'));
const byKind=Object.fromEntries(['agent','skill','command'].map(kind=>[kind,[...names].filter(n=>sources[n].kind===kind)]));
const profiles={base:{},noIntent:{FSR_INTENT_MODE:'off'},noTaxonomy:{FSR_CODING_TAXONOMY:'0'}};
for(const row of rows) {
  const event={hook_event_name:'UserPromptSubmit',prompt:row.prompt,cwd:root};
  row.lexical=hook.search(db,row.prompt).map(h=>h.name);
  for(const [key,overrides] of Object.entries(profiles)) {
    let snap;
    const out=hook.run(event,'claude',{...base,...overrides},s=>{snap=s});
    assert(snap,'Missing hook capture '+row.id);
    row[key]=snap.shown_candidates;
    if(key!=='base')continue;
    row.intent=snap.intent_filter.decision;
    row.delivery=snap.delivery;
    row.route=snap.retrieval_route;
    const context=out?.hookSpecificOutput?.additionalContext||'';
    assert.equal(Boolean(context),row.base.length>0);
    if(process.argv.includes('--process')){
      const env=Object.fromEntries(Object.entries(process.env).filter(([k])=>!k.startsWith('FSR_')));
      const start=performance.now();
      const p=spawnSync(process.execPath,[entry,'claude'],{input:JSON.stringify(event),encoding:'utf8',env:{...env,...base},timeout:10000});
      const ms=performance.now()-start;
      assert.equal(p.status,0,p.stderr);
      assert.equal(p.stdout.trim()?JSON.parse(p.stdout).hookSpecificOutput?.additionalContext||'':'',context,row.id);
      timings.push(ms);
    }
  }
  // Diagnostic only. One lexical candidate per explicit clause, no change to the host.
  // Preserve the intent check and fall back if either side has no candidate.
  const clauses=hook.compoundClauses(row.prompt);
  row.split=clauses.length===2;
  const pair=clauses.map(c=>hook.search(db,c.query,{eligible:byKind[c.kind]})[0]?.name);
  row.pilot=row.split && pair.every(Boolean) &&
    require(path.resolve('src/fastskillretrieval/assets/fsr-intent.cjs')).evaluate(row.prompt).decision==='pass'
    ? pair : row.base;
  // Separate hypothesis: preserve baseline order, prepend up to 2 type matches
  // only when one kind is explicit and the intent filter already passed.
  const kinds=Object.entries({command:/\b(commands?|comand[oi])\b/i,agent:/\b(subagents?|agents?|agent[ei]|subagenti)\b/i,skill:/\bskills?\b/i})
    .filter(([,re])=>re.test(row.prompt)).map(([k])=>k);
  const extra=kinds.length===1 && row.intent==='pass' ?
    hook.search(db,row.prompt,{eligible:byKind[kinds[0]]}).slice(0,2).map(h=>h.name) : [];
  row.typed=[...new Set([...extra,...row.base])].slice(0,5);
}
db.close();
function metrics(data,key){
  const one=data.filter(r=>r.groups.length===1), multi=data.filter(r=>r.groups.length>1), neg=data.filter(r=>!r.groups.length);
  const hits=k=>one.filter(r=>r[key].slice(0,k).some(n=>r.groups[0].includes(n))).length;
  return {single:one.length,top1:hits(1),top3:hits(3),multi:multi.length,
    complete:multi.filter(r=>r.groups.every(g=>r[key].some(n=>g.includes(n)))).length,
    negatives:neg.length,falsePositives:neg.filter(r=>r[key].length).length,
    missingCases:data.filter(r=>r.missing.length).length};
}
const summary={};
for(const lang of ['en','it']){
  const data=rows.filter(r=>r.lang===lang);
  summary[lang]=Object.fromEntries(['lexical',...Object.keys(profiles),'pilot','typed'].map(k=>[k,metrics(data,k)]));
}
timings.sort((a,b)=>a-b);
const meta={commit:execFileSync('git',['rev-parse','HEAD'],{encoding:'utf8'}).trim(),node:process.version,
  platform:process.platform,enabled:names.size,cases:rows.length,processChecks:timings.length,p95ms:timings[Math.ceil(.95*timings.length)-1]};
console.log(JSON.stringify({meta,summary,rows},null,2));
