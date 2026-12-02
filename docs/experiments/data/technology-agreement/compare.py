"""Measure four production selection policies with the real hook's parser and fallback."""
import json
import subprocess
import sys
from pathlib import Path

from fastskillretrieval.compound import Router

here = Path(__file__).parent
directory = Path(sys.argv[1])
router = Router(directory)
seen = set()
results = {}
for fixture in ("cases.tsv", "taxonomy.tsv"):
    cases = [line.split("|") for line in (here / fixture).read_text().splitlines()]
    queries = [r[2] for r in cases]
    assert not seen.intersection(queries)
    seen.update(queries)
    prep = subprocess.run(["node", str(here / "compare.cjs"), str(directory / "registry.sqlite3")],
                          input=json.dumps(queries), text=True, capture_output=True, check=True)
    for (lang, labels, prompt), row in zip(cases, json.loads(prep.stdout), strict=True):
        groups = [part.split(",") for part in labels.split(";")] if labels else []
        ranks = list(router.ranks(row["clauses"])) if row["clauses"] else []
        for policy in ("strict", "technology", "taxonomy", "both"):
            names = [router.choose(r, policy) for r in ranks]
            if len(names) != 2 or not all(names):
                names = row["base"]
            counts = results.setdefault((fixture, lang, policy), [0]*5)
            covered = sum(bool(set(g)&set(names)) for g in groups)
            counts[0] += int(len(groups)==2 and covered==2)
            counts[1] += covered if len(groups)==2 else 0
            counts[2] += sum(n not in sum(groups, []) for n in names)
            counts[3] += int(not groups and bool(names))
            counts[4] += int(len(groups)==2)
print("set lang policy complete groups noise falseTriggers multi")
for key, counts in results.items():
    print(*key, *counts)
