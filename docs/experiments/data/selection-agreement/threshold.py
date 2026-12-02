"""Remove the absolute floor exclusively for corroborated compound candidates."""
import csv
import hashlib
import json

from compound import (HERE, RUN, candidate, catalog, measure, parts, previous_sets, read,
                      route, score_queries, select, targeted_cases)


def corroborated(row, kind, kinds):
    lexical = [name for name, _ in row["ranks"]["fields-typed"][:5]]
    dense = [name for name, _ in row["dense"] if kinds[name] == kind][:3]
    shared = [name for name in lexical if name in dense]
    if shared:
        return min(shared, key=lambda n: lexical.index(n) + dense.index(n))
    return candidate(row, kind, kinds)


def run():
    path = HERE / "threshold.tsv"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == "f60d5e4297115123a31f1b3b578320bc81bc5013bc487077c0a49fc53d90acc1"
    records = list(catalog())
    kinds = {r["name"]: r["kind"] for r in records}
    previous = read(RUN / "compound.json")
    primary = read(RUN / "confirm.json")
    sets = previous_sets()
    seen = {r["prompt"] for rows in sets.values() for r in rows}
    for r in primary["predictions"] + targeted_cases():
        seen.add(r["prompt"])
    fresh = []
    with path.open(encoding="utf-8") as file:
        for lang, kind, labels, prompt in csv.reader(file, delimiter="|"):
            assert prompt not in seen
            seen.add(prompt)
            groups = [part.split(",") for part in labels.split(";")] if labels else []
            expected = sum(groups, [])
            assert set(expected) <= kinds.keys()
            fresh.append(dict(lang=lang, kind=kind, groups=groups, expect=expected, prompt=prompt))
    # For older queries only rows processed by the splitter can change.
    rows = [r for r in previous["detail"] if r["attempted"]]
    inputs = [(r["prompt"], route(r["prompt"])) for r in fresh]
    for r in fresh + rows:
        inputs.extend(parts(r["prompt"]))
    signals = score_queries(inputs, records)

    def split_result(prompt, full, choose):
        chosen = [choose(signals[clause, kind], kind, kinds) for clause, kind in parts(prompt)]
        return chosen if len(chosen) == 2 and all(chosen) else full

    changed = []
    for r in rows:
        control = split_result(r["prompt"], r["control"], candidate)
        assert control == r["compound"]
        proposal = split_result(r["prompt"], r["control"], corroborated)
        if proposal != control:
            changed.append(dict(suite=r["suite"], prompt=r["prompt"], expected=r["expected"],
                                groups=r["groups"], control=control, proposal=proposal))
    for r in fresh:
        signal = signals[r["prompt"], route(r["prompt"])]
        base = select(signal, kinds, primary["winner"])
        r.update(single=base, control=split_result(r["prompt"], base, candidate),
                 proposal=split_result(r["prompt"], base, corroborated),
                 attempted=bool(parts(r["prompt"])))
    results = {}
    for lang in ("it", "en"):
        for subset in ("all", "multi", "single", "negative"):
            rows = [r for r in fresh if r["lang"] == lang and (
                subset == "all" or subset == r["kind"] or
                subset == "single" and r["kind"] not in ("negative", "multi"))]
            results[f"{lang}-{subset}"] = {key: measure(rows, [r[key] for r in rows])
                                           for key in ("single", "control", "proposal")}
    return dict(suites=results, predictions=fresh, replayChanges=changed)


if __name__ == "__main__":
    (RUN / "threshold.json").write_text(json.dumps(run(), ensure_ascii=False, indent=2) + "\n")
