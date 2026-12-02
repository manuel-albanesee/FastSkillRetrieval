"""One fixed intervention for explicit mixed-type requests on replay and a targeted holdout."""
import csv
import hashlib
import json
import re
import subprocess
from pathlib import Path

import numpy as np

from experiment import (FILLER, HERE, LAB, SQLITE, Index, catalog, has_text_task, measure,
                        previous_sets, read, route, select, unique)
from embedding import e5

RUN = Path(".icm/selection-agreement")
SPLIT = re.compile(r"(?:,?\s+(?:e poi|e|poi|and then|and|then)\s+|;\s*)", re.I)
ACTION = re.compile(
    r"(?:delega\w*|affida\w*|chiedi|carica|usa|suggerisci|indicami|trova|seleziona|"
    r"ask|delegate|load|use|suggest|find|select)\b", re.I)
QUOTED = re.compile(r'["“”«»]')
KIND = {
    "agent": re.compile(r"\b(?:subagents?|subagent[ei]|agents?|agente)\b", re.I),
    "command": re.compile(r"\b(?:comand[oi]|commands?)\b", re.I),
    "skill": re.compile(r"\bskills?\b", re.I),
}


def parts(prompt):
    if QUOTED.search(prompt) or has_text_task(prompt) or not ACTION.match(prompt):
        return []
    for boundary in SPLIT.finditer(prompt):
        left, right = prompt[:boundary.start()], prompt[boundary.end():]
        if not ACTION.match(right):
            continue
        kinds = [[k for k, pattern in KIND.items() if pattern.search(part)] for part in (left, right)]
        if len(kinds[0]) == len(kinds[1]) == 1 and kinds[0] != kinds[1]:
            return [(left, kinds[0][0]), (right, kinds[1][0])]
    return []


def targeted_cases():
    file = HERE / "compound.tsv"
    assert hashlib.sha256(file.read_bytes()).hexdigest() == "3a21f3f22b322cb34c900b8ed96e854b44910a664e481272877e3f779eaa2ba2"
    cases = []
    with file.open(encoding="utf-8") as stream:
        for lang, kind, expected, prompt in csv.reader(stream, delimiter="|"):
            groups = [part.split(",") for part in expected.split(";")] if expected else []
            cases.append(dict(prompt=prompt, lang=lang, kind=kind, groups=groups, expect=sum(groups, [])))
    return cases


def score_queries(keys, records):
    unique_keys = sorted(set(keys), key=lambda x: (x[0], x[1] or ""))
    prompts = list(dict.fromkeys(q for q, _ in unique_keys))
    rows = json.loads(subprocess.run(
        ["node", str(HERE / "prepare.cjs"), str(SQLITE)], text=True, capture_output=True, check=True,
        input=json.dumps([{"prompt": q} for q in prompts]),
    ).stdout)
    lex = Index(records, "fields")
    names = sorted(r["name"] for r in records)
    with np.load(LAB / "models/e5-catalog.npz") as cache:
        assert cache["names"].tolist() == names
        values = e5()(["query: " + q for q in prompts]) @ cache["fields"].T
    by_prompt = {}
    for row, scores in zip(rows, values, strict=True):
        terms = unique(row["terms"] + [en for _, options in row["options"] for en in options])
        dense = [(names[i], float(scores[i])) for i in np.argsort(-scores, kind="stable")[:35]]
        by_prompt[row["prompt"]] = row, dense, [t for t in terms if t not in FILLER]
    result = {}
    for query, kind in unique_keys:
        row, dense, terms = by_prompt[query]
        result[query, kind] = dict(row, dense=dense, ranks={"fields-typed": lex.search(terms, restrict_kind=kind)})
    return result


def candidate(row, kind, kinds):
    lexical = [n for n, score in row["ranks"]["fields-typed"][:5] if score >= 12]
    semantic = [n for n, _ in row["dense"] if kinds[n] == kind][:3]
    shared = [n for n in lexical if n in semantic]
    if shared:
        return min(shared, key=lambda n: lexical.index(n) + semantic.index(n))
    return next(iter(lexical), None)


def run():
    record_list = list(catalog())
    kinds = {r["name"]: r["kind"] for r in record_list}
    primary = read(RUN / "confirm.json")
    winner = primary["winner"]
    sets = previous_sets()
    seen = {r["prompt"] for rows in sets.values() for r in rows}
    previous = primary["predictions"]
    fresh = targeted_cases()
    assert len({r["prompt"] for r in fresh}) == len(fresh)
    assert not {r["prompt"] for r in fresh} & (seen | {r["prompt"] for r in previous})
    for row in previous + fresh:
        assert all(n in kinds for group in row["groups"] for n in group)
        suite = "recheck-" if "outputs" in row else "target-"
        sets.setdefault(suite + row["lang"], []).append(dict(row, expect=sum(row["groups"], [])))
    inputs = [(r["prompt"], route(r["prompt"])) for r in fresh]
    for rows in sets.values():
        for row in rows:
            inputs.extend(parts(row["prompt"]))
    scores = score_queries(inputs, record_list)
    metrics, affected = {}, []
    for suite, rows in sets.items():
        control, alternative = [], []
        for row in rows:
            prompt = row["prompt"]
            if "outputs" in row:
                names = row["outputs"][winner]
            else:
                full = row if "dense" in row else scores[prompt, route(prompt)]
                names = select(full, kinds, winner)
            control.append(names)
            chosen = [candidate(scores[clause, kind], kind, kinds) for clause, kind in parts(prompt)]
            out = chosen if len(chosen) == 2 and all(chosen) else names
            alternative.append(out)
            if chosen or suite.startswith("target-"):
                affected.append(dict(suite=suite, prompt=prompt, expected=row["expect"], groups=row.get("groups"),
                                     control=names, compound=out, attempted=bool(chosen)))
        metrics[suite] = {label: measure(rows, predictions, agent_only=(suite == "agent"))
                          for label, predictions in (("control", control), ("compound", alternative))}
    return dict(control=winner, suites=metrics, detail=affected)


if __name__ == "__main__":
    (RUN / "compound.json").write_text(json.dumps(run(), ensure_ascii=False, indent=2) + "\n")
