"""One frozen candidate selection rule on explicit mixed-type requests."""
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "selection-agreement"))
from compound import candidate, catalog, measure, parts, previous_sets, route, score_queries, select
from lexical import TECH
from threshold import corroborated

TECHNOLOGIES = set(TECH) | {"flutter", "swift", "cpp", "csharp", "dart", "celery"}
ALIASES = {"c++": "cpp", "c#": "csharp", "golang": "go", "postgres": "postgresql"}


def technologies(text):
    words = re.findall(r"c\+\+|c#|[a-z0-9]+", text.lower())
    return {ALIASES.get(w, w) for w in words} & TECHNOLOGIES


def anchored(query, signal, kind, kinds):
    wanted = technologies(query)
    lex = [n for n, _ in signal["ranks"]["fields-typed"][:10]]
    dense = [n for n, _ in signal["dense"] if kinds[n] == kind][:8]
    matches = [n for n in lex if n in dense and wanted & technologies(n)]
    if matches:
        return min(matches, key=lambda n: lex.index(n) + dense.index(n))
    return candidate(signal, kind, kinds)


def run():
    records = list(catalog())
    kinds = {r["name"]: r["kind"] for r in records}
    fixture = HERE / "cases.tsv"
    assert hashlib.sha256(fixture.read_bytes()).hexdigest() == "7392bfeb0a6e5555b36417aa9c7a0d7eef5a17cb8d1db41536fe9853ffd5ddad"
    rows = []
    previous = HERE.parent / "selection-agreement"
    seen = {r["prompt"] for suite in previous_sets().values() for r in suite}
    for path in previous.glob("*.tsv"):
        if path.name != "screen-results.tsv":
            seen.update(line.split("|")[-1] for line in path.read_text().splitlines())
    for line in csv.reader(fixture.read_text().splitlines(), delimiter="|"):
        lang, expected, prompt = line
        assert prompt not in seen
        seen.add(prompt)
        groups = [part.split(",") for part in expected.split(";")] if expected else []
        assert set(sum(groups, [])) <= kinds.keys()
        rows.append(dict(lang=lang, prompt=prompt, groups=groups, expect=sum(groups, []), suite="new"))
    for row in json.loads((previous / "threshold-results.json").read_text())["predictions"]:
        rows.append(dict(row, suite="replay"))
    keys = [(r["prompt"], route(r["prompt"])) for r in rows]
    keys.extend(key for r in rows for key in parts(r["prompt"]))
    signals = score_queries(keys, records)
    for r in rows:
        prompt = r["prompt"]
        base = select(signals[prompt, route(prompt)], kinds, "promote/5/3")
        for policy in ("strict", "relaxed", "tech"):
            names = []
            for q, kind in parts(prompt):
                signal = signals[q, kind]
                if policy == "tech":
                    name = anchored(q, signal, kind, kinds)
                else:
                    choose = candidate if policy == "strict" else corroborated
                    name = choose(signal, kind, kinds)
                names.append(name)
            r[policy] = names if len(names) == 2 and all(names) else base
        if r["suite"] == "replay":
            assert r["strict"] == r["control"] and r["relaxed"] == r["proposal"]
    metrics = {}
    for suite in ("replay", "new"):
        for lang in ("it", "en"):
            for multi in (True, False):
                subset = [r for r in rows if r["suite"] == suite and r["lang"] == lang
                          and (not multi or len(r["groups"]) > 1)]
                metrics[f"{suite}/{lang}/{'multi' if multi else 'all'}"] = {
                    p: measure(subset, [r[p] for r in subset]) for p in ("strict", "relaxed", "tech")}
    return dict(metrics=metrics, predictions=rows)


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
