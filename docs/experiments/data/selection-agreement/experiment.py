"""Reproduce the selection experiment from the pinned retrieval-combinations run."""
import argparse
import csv
import hashlib
import itertools
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
LAB = Path(".icm/retrieval-combinations").resolve()
sys.path.insert(0, str(LAB / "01_screen"))
from lexical import FILLER, SQLITE, Index, catalog, route, unique
from rank import has_text_task, measure

CONTROL = "fields-typed-type-only12"
METRICS = ("allRequired", "r1", "mrr", "noise", "negNamed")
FROZEN = "a5be3d447b7015c1e8ed0bf9af5e66ebf4443e1462f2e853653c3e2e269c4232"


def read(path):
    return json.loads(path.read_text())


def previous_sets():
    sets = {}
    for stage in ("01_screen", "02_confirm"):
        phase = LAB / stage
        data = read(phase / "lexical.json")
        dense = read(phase / "emb-e5.json")["ranks"]
        for rows in data.values():
            for row in rows:
                row["dense"] = dense[row["prompt"]]["e5-fields"]
        sets.update(data)
    return sets


def new_sets(records):
    from embedding import e5

    fixture = HERE / "confirmation.tsv"
    assert hashlib.sha256(fixture.read_bytes()).hexdigest() == FROZEN
    rows = []
    for lang, kind, labels, prompt in csv.reader(fixture.open(encoding="utf-8"), delimiter="|"):
        groups = [part.split(",") for part in labels.split(";")] if labels else []
        rows.append(dict(lang=lang, kind=kind, groups=groups, expect=sum(groups, []), prompt=prompt))
    rows = json.loads(subprocess.run(
        ["node", str(HERE / "prepare.cjs"), str(SQLITE)], input=json.dumps(rows),
        capture_output=True, check=True, text=True,
    ).stdout)
    lex = Index(records, "fields")
    names = sorted(r["name"] for r in records)
    with np.load(LAB / "models/e5-catalog.npz") as cache:
        assert cache["names"].tolist() == names
        scores = e5()(["query: " + r["prompt"] for r in rows]) @ cache["fields"].T
    sets = {}
    for row, values in zip(rows, scores, strict=True):
        assert set(row["expect"]) <= set(names)
        terms = unique(row["terms"] + [en for _, options in row["options"] for en in options])
        terms = [t for t in terms if t not in FILLER]
        row["ranks"] = {"fields-typed": lex.search(terms, restrict_kind=route(row["prompt"]))}
        row["dense"] = [(names[i], float(values[i])) for i in np.argsort(-values, kind="stable")[:35]]
        sets.setdefault(row["lang"], []).append(row)
    return sets


def baseline(row, kinds):
    if has_text_task(row["prompt"]):
        return []
    kind = route(row["prompt"])
    if kind:
        eligible = [n for n, s in row["ranks"]["fields-typed"] if kinds[n] == kind and s >= 12]
        if eligible:
            return eligible[:2]
    return [h["name"] for h in row["baseline"]]


def select(row, kinds, config):
    names = baseline(row, kinds)
    if config == CONTROL or has_text_task(row["prompt"]):
        return names
    action, lex_depth, dense_depth = config.split("/")
    if not names and action != "rescue":
        return names
    kind = route(row["prompt"])
    lexical = [n for n, s in row["ranks"]["fields-typed"][:int(lex_depth)] if s >= 12]
    semantic = [n for n, _ in row["dense"] if not kind or kinds[n] == kind][:int(dense_depth)]
    # Only promote a jointly supported candidate. Preserve previous order on ties.
    agreed = [n for n in lexical if n in semantic and (action != "order" or n in names)]
    if not agreed:
        return names
    first = min(agreed, key=lambda n: lexical.index(n) + semantic.index(n))
    if action == "rescue" and names:
        return names
    ordered = [first, *(n for n in names if n != first)]
    if action == "short":
        return ordered[:2]
    return ordered[:max(1, len(names))]


def evaluate(sets, kinds, configs):
    return {suite: {config: measure(rows, [select(r, kinds, config) for r in rows], agent_only=(suite == "agent")) for config in configs}
            for suite, rows in sets.items()}


def deltas(table, config):
    return [[t[config][key] - t[CONTROL][key] for key in METRICS] for t in table.values()]


def screen(sets, kinds):
    configs = [CONTROL, *("/".join(map(str, v)) for v in itertools.product(
        ("order", "promote", "short", "rescue"), (1, 3, 5), (1, 3, 5)))]
    table = evaluate(sets, kinds, configs)
    for stage in ("01_screen", "02_confirm"):
        for suite, policies in read(LAB / stage / "metrics.json")["selection"].items():
            if suite not in sets:  # Historical reports also include per-kind slices.
                continue
            assert table[suite][CONTROL] == policies[CONTROL], suite

    def admissible(config):
        return all(full >= 0 and top >= 0 and noise <= 0 and fp <= 0
                   for full, top, _, noise, fp in deltas(table, config))

    def key(config):
        ds = deltas(table, config)
        return tuple(sum(d[i] for d in ds) * sign for i, sign in ((0, 1), (1, 1), (3, -1), (4, -1)))
    winner = max((c for c in configs if admissible(c)), key=key)
    return dict(control=CONTROL, winner=winner, admissible=[c for c in configs if admissible(c)], suites=table)


def confirm(sets, kinds, winner):
    configs = list(dict.fromkeys((CONTROL, winner)))
    results = evaluate(sets, kinds, configs)
    by_prompt = []
    for rows in sets.values():
        for row in rows:
            by_prompt.append({k: row[k] for k in ("prompt", "lang", "kind", "groups")} |
                             {"outputs": {c: select(row, kinds, c) for c in configs},
                              "hook": [h["name"] for h in row["baseline"]]})
    for suite, rows in sets.items():
        results[suite]["hook"] = measure(rows, [[h["name"] for h in row["baseline"]] for row in rows])
    return dict(winner=winner, suites=results, predictions=by_prompt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("screen", "confirm"))
    parser.add_argument("--out", type=Path, default=Path(".icm/selection-agreement"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    records = list(catalog())
    kinds = {r["name"]: r["kind"] for r in records}
    if args.stage == "screen":
        result = screen(previous_sets(), kinds)
    else:
        sets = new_sets(records)
        old_prompts = {r["prompt"] for rows in previous_sets().values() for r in rows}
        assert not any(r["prompt"] in old_prompts for rows in sets.values() for r in rows)
        result = confirm(sets, kinds, read(args.out / "screen.json")["winner"])
    (args.out / (args.stage + ".json")).write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print("Selected:", result["winner"])
