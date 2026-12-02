"""Audit advisory graph edges and test one-hop expansion on the same candidate budgets."""
import collections
import json
import sqlite3
import sys

from lexical import ROOT, SQLITE, interleave, rrf
from rank import measure


def run(confirm):
    phase=ROOT/("02_confirm" if confirm else "01_screen")
    db=sqlite3.connect(SQLITE.with_name("graph.sqlite3").as_uri()+"?mode=ro",uri=True)
    version,=db.execute("SELECT max(catalog_id) FROM snapshots").fetchone()
    records=db.execute("""SELECT source.name,target.name,e.relation,e.authority FROM edges e
        JOIN nodes source ON e.catalog_id=source.catalog_id AND e.source=source.id
        JOIN nodes target ON e.catalog_id=target.catalog_id AND e.target=target.id
        WHERE e.catalog_id=? ORDER BY source.name,target.name""",(version,)).fetchall()
    db.close()
    forward, both=collections.defaultdict(set),collections.defaultdict(set)
    for source,target,_,_ in records:
        forward[source].add(target)
        both[source].add(target)
        both[target].add(source)
    report={"edges":len(records),"relationAuthority":sorted({(r,a) for _,_,r,a in records}),"sets":{}}
    for group,rows in json.loads((phase/"lexical.json").read_text()).items():
        versions={}
        for base in ("bm25","dual-bilingual"):
            for mode,graph in (("forward",forward),("both",both),("base",{})):
                all_pools=[]
                for row in rows:
                    initial=row["ranks"][base]
                    seed=[name for name,_ in initial[:5]]
                    scores=collections.Counter()
                    for rank,n in enumerate(seed,1):
                        ns=graph.get(n,())
                        for neighbor in ns:
                            scores[neighbor]+=1/(rank*max(1,len(ns)))
                    expanded=sorted(scores.items(),key=lambda x:(-x[1],x[0]))[:10]
                    out=initial if mode=="base" else interleave(initial,expanded) if mode=="both" else rrf(initial,expanded,weights=[1,.6])
                    all_pools.append([n for n,_ in out[:20]])
                versions[f"{base}-{mode}"]=measure(rows,all_pools,pool=True)
        report["sets"][group]=versions
    (phase/"metrics-graph.json").write_text(json.dumps(report,indent=2)+"\n")
    print(report["edges"],report["relationAuthority"])


if __name__=="__main__":
    run("--confirm" in sys.argv)
