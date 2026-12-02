"""Audit every old prompt for which the shared clause parser can change the result."""
import json
from run import HERE, anchored, catalog, parts, score_queries
from compound import candidate

rows = json.loads((HERE.parent / "selection-agreement/compound-results.json").read_text())["detail"]
active = [r for r in rows if r["attempted"]]
records = list(catalog())
kinds = {r["name"]: r["kind"] for r in records}
signals = score_queries([part for r in active for part in parts(r["prompt"])], records)
for row in active:
    clauses = parts(row["prompt"])
    old = [candidate(signals[q, k], k, kinds) for q, k in clauses]
    assert (old if all(old) else row["control"]) == row["compound"]
    new = [anchored(q, signals[q, k], k, kinds) for q, k in clauses]
    row["technology"] = new if all(new) else row["control"]
print(json.dumps(active, ensure_ascii=False, indent=2))
