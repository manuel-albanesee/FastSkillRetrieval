"""Compare reranking full and reduced pools, including conditional reranking."""
import json
import sys
from time import perf_counter

import numpy as np

from lexical import ROOT, build_fields, catalog
from rank import measure, name_list

sys.path.insert(0,str(ROOT.parent/"retrieval-it/01_screen"))
from neural import Model


def run(confirm):
    phase = ROOT/("02_confirm" if confirm else "01_screen")
    data = json.loads((phase/"lexical.json").read_text())
    if not confirm:
        data = {k:v for k,v in data.items() if k in ("dev","it","replay","agent","mixed","prior-en")}
    catalog_docs = {}
    for record in catalog():
        title, desc, when, tech, _, _ = build_fields(record)
        catalog_docs[record["name"]] = f"{title}. {desc} When to use: {when} Technology: {tech}"[:520]
    model = Model(ROOT.parent/"retrieval-it/01_screen/models/cross")
    results = {}
    for dataset, rows in data.items():
        times = []
        rankings = []
        for row in rows:
            rank = name_list(row["ranks"]["dual-bilingual"],20)
            started = perf_counter()
            scores = model.score([(row["prompt"],catalog_docs[name]) for name in rank])
            times.append((perf_counter()-started)*1000)
            rankings.append(list(zip(rank,map(float,scores))))
        results[dataset] = {"p95PlatformMs": float(np.percentile(times,95))}
        for k in (5,8,20):
            for cut in (1,2,3):
                for mode in ("all","only-hook-hits","miss-only","uncertain"):
                    out = []
                    for row,rank in zip(rows,rankings):
                        hits = [h["name"] for h in row["baseline"]]
                        # Hook eligibility is kept for the second variant. Uncertain cases have no result or weak coverage.
                        uncertain = not hits or max(h.get("weighted",0)/max(1,h["terms"]) for h in row["baseline"])<.3
                        if mode=="only-hook-hits" and not hits:
                            out.append([])
                        elif mode=="miss-only" and hits or mode=="uncertain" and not uncertain:
                            out.append(hits)
                        else:
                            ordered = sorted(rank[:k],key=lambda x:-x[1])[:cut]
                            out.append([name for name,score in ordered if mode=="all" or score>=0])
                    results[dataset][f"cross{k}-top{cut}-{mode}"] = measure(rows,out,agent_only=dataset=="agent")
        print(dataset, round(results[dataset]["p95PlatformMs"],1), flush=True)
    (phase/"metrics-cross.json").write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    run("--confirm" in sys.argv)
