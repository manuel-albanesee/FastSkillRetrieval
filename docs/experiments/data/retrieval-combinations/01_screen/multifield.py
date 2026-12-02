"""Compare separate e5 field vectors with concatenated descriptors."""
import json
import sys
from time import perf_counter

import numpy as np

from embedding import e5
from lexical import ROOT, build_fields, catalog, rrf


def run(confirm):
    phase = ROOT/("02_confirm" if confirm else "01_screen")
    case_file = phase/("cases-prepared.json" if confirm else "../00_inputs/cases.json")
    sets = json.loads(case_file.read_text())
    prompts = list(dict.fromkeys(r["prompt"] for rows in sets.values() for r in rows))
    records = sorted(catalog(), key=lambda record:record["name"])
    names = [record["name"] for record in records]
    started = perf_counter()
    encode = e5()
    load_ms = (perf_counter()-started)*1000
    cache = ROOT/"models/e5-multifield.npz"
    fields = ("identity","intent","scope")
    if not cache.exists():
        docs = {key:[] for key in fields}
        for r in records:
            title, desc, when, tech, topics, _ = build_fields(r)
            docs["identity"].append(f"{title}. Technology: {tech}")
            docs["intent"].append(f"{desc}. When to use: {when}")
            docs["scope"].append(f"{title}. Topics: {topics}")
        index_started = perf_counter()
        stored = {key:encode(["passage: "+d for d in docs[key]]) for key in fields}
        np.savez_compressed(cache,names=np.array(names),**stored)
        print("field index seconds", round(perf_counter()-index_started,2),flush=True)
    stored = np.load(cache)
    assert stored["names"].tolist()==names
    query_started = perf_counter()
    queries = encode(["query: "+p for p in prompts])
    scores = {key:queries@stored[key].T for key in fields}
    query_seconds = perf_counter()-query_started
    weights = (.35,.5,.15)
    payload = {}
    for i,p in enumerate(prompts):
        ranks=[]
        for key in fields:
            v=scores[key][i]
            chosen=np.argsort(-v,kind="stable")[:35]
            ranks.append([(names[k],float(v[k])) for k in chosen])
        combined=sum(weight*scores[key][i] for weight,key in zip(weights,fields))
        chosen=np.argsort(-combined,kind="stable")[:35]
        payload[p]={
            "e5-multifield":[(names[k],round(float(combined[k]),6)) for k in chosen],
            "e5-multifield-rrf":rrf(*ranks,weights=weights)[:35],
        }
    report = {"ranks":payload,"modelLoadMs":load_ms,"queryBatchS":query_seconds}
    (phase/"emb-e5multi.json").write_text(json.dumps(report,ensure_ascii=False)+"\n")
    print("field query seconds",round(query_seconds,2),flush=True)


if __name__=="__main__":
    run("--confirm" in sys.argv)
