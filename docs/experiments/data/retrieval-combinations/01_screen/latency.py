"""Measure SQLite search in process separately from model startup and encoding."""
import json
from time import perf_counter_ns

import numpy as np

from lexical import FILLER, ROOT, Index, catalog, rrf, unique


def run():
    cases=json.loads((ROOT/"00_inputs/cases.json").read_text())["replay"]
    docs=list(catalog())
    baseline=Index(docs,"base")
    expanded=Index(docs,"bilingual")
    inputs=[]
    for c in cases:
        translated=unique(c["terms"]+[en for _, options in c["options"] for en in options])
        inputs.append((translated,[t for t in translated if t not in FILLER]))
    for left,right in inputs[:8]:
        rrf(baseline.search(left),expanded.search(right))
    tests={
        "bm25": lambda l,r:baseline.search(l),
        "structured-bilingual": lambda l,r:expanded.search(r),
        "both-bm25-rrf": lambda l,r:rrf(baseline.search(l),expanded.search(r)),
    }
    metrics={}
    for name,op in tests.items():
        measures=[]
        for _ in range(7):
            for pair in inputs:
                started=perf_counter_ns()
                assert isinstance(op(*pair),list)
                measures.append((perf_counter_ns()-started)/1_000_000)
        metrics[name]={"n":len(measures),"p50":float(np.median(measures)),"p95":float(np.percentile(measures,95))}
    (ROOT/"01_screen/latency.json").write_text(json.dumps(metrics,indent=2)+"\n")
    print(metrics)


if __name__=="__main__":
    run()
