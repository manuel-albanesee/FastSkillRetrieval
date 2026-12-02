"""Compare frozen candidate generation and selection policies on grouped cases."""
import argparse
import copy
import itertools
import json
import re
from pathlib import Path
from time import perf_counter

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, make_pipeline

from lexical import ROOT, FILLER, TECH, catalog, interleave, name_words, route, rrf, words

TRAIN = ("dev", "it", "prior-it", "prior-en")
LEXICAL = ("bm25", "fields", "fields-no-sections", "fields-bilingual", "dual-fields",
           "dual-bilingual", "fields-typed", "typed-mix", "dual-bilingual-translation")
TEXT_TASK = re.compile(
    r"\b(?:traduci|translate|trascrivi|transcribe|sostituisci|replace|riscrivi|rewrite|"
    r"ordine alfabetico|alphabetical order|riporta soltanto|scrivi solo|rendi più gentile|"
    r"repeat the|copia la frase|copy the sentence|format the text|trasforma la frase)\b", re.I,
)
TEXT_OBJECT = re.compile(
    r"[\"“”«»]|\b(?:frase|sentence|stringa|string|titolo|title|etichette|labels|paragrafo|paragraph|"
    r"messaggio precedente|line|riga|risposta|response|numero|number|testo|text)\b", re.I
)
DOUBLE_ROUTE = re.compile(r"\b(?:skill|manuale)\b", re.I)
CANONICAL_META = ("bm25", "orig", "fields", "fields-bilingual", "fields-typed", "translated")
ML_THRESHOLDS = (0.20, 0.35, 0.50, 0.65)
DENSE_POOLS = ("e5-flat", "e5-fields", "e5-multifield", "e5-multifield-rrf", "tool-fields", "qwen-fields")
HARD_CASES = ("replay", "agent", "mixed")
AMPLIFIED = {"postgres": "postgresql", "golang": "go", "js": "javascript", "ts": "typescript", "k8s": "kubernetes"}
KIND_WORDS = {"skill", "agent", "command", "commands", "comando", "comandi", "subagent", "subagente", "subagents"}


def record_map():
    return {r["name"]: r["kind"] for r in catalog()}


def actual_groups(row):
    return row.get("groups", [row["expect"]] if row["expect"] else [])


def measure(rows, outputs, *, pool=False, agent_only=False):
    positives = [i for i,row in enumerate(rows) if row["expect"]]
    negatives = [i for i,row in enumerate(rows) if not row["expect"]]
    effective = [[n for n in names if n.startswith("agent--")][:3] if agent_only else names for names in outputs]
    ranks = [next((j for j,name in enumerate(effective[i], 1) if name in rows[i]["expect"]), 0) for i in positives]
    denom = max(1, len(positives))
    group_matches = [sum(bool(set(effective[i]) & set(g)) for g in actual_groups(rows[i])) for i in positives]
    group_totals = [len(actual_groups(rows[i])) for i in positives]
    m = {
        "positives": len(positives), "negatives": len(negatives), "named": sum(r>0 for r in ranks),
        "r1": ranks.count(1), "r3": sum(0<r<=3 for r in ranks),
        "mrr": round(sum(1/r for r in ranks if r)/denom, 4),
        "allRequired": sum(a==b for a,b in zip(group_matches,group_totals)),
        "essentialFound": sum(group_matches), "essentialTotal": sum(group_totals),
    }
    if not pool:
        m["noise"] = sum(n not in row["expect"] for row, out in zip(rows,effective) for n in out)
        m["negNamed"] = sum(bool(effective[i]) for i in negatives)
    return m


def name_list(rank,limit):
    return [name for name,_ in rank[:limit]]


def load(confirm):
    phase = ROOT/("02_confirm" if confirm else "01_screen")
    cases = json.loads((phase/"lexical.json").read_text())
    embeds = {}
    for key in ("e5", "e5multi", "tool", "qwen"):
        f = phase/f"emb-{key}.json"
        if f.exists():
            payload = json.loads(f.read_text())
            embeds[key] = {k:v for k,v in payload.items() if k!="ranks"}
            for rows in cases.values():
                for row in rows:
                    row["ranks"].update(payload["ranks"][row["prompt"]])
    return cases, embeds


def add_combinations(rows):
    for row in rows:
        ranks = row["ranks"]
        for index in LEXICAL:
            for dense in DENSE_POOLS:
                if dense in ranks:
                    ranks[f"{index}+{dense}"] = rrf(ranks[index], ranks[dense], weights=[1,0.75])[:35]
                    if index in ("dual-fields","fields-typed"):
                        ranks[f"{index}+{dense}-quota"] = interleave(ranks[index], ranks[dense])[:35]
        present=[key for key in ("e5-fields","tool-fields","qwen-fields") if key in ranks]
        if len(present)>1:
            for left,right in itertools.combinations(present,2):
                ranks[f"{left}+{right}"]=rrf(ranks[left],ranks[right])[:35]
                key=f"dual-fields+{left}+{right}"
                ranks[key]=rrf(ranks["dual-fields"],ranks[left],ranks[right],weights=[1,.45,.45])[:35]
            dense_rankings=[ranks[key] for key in present]
            ranks["dense-fusion"]=rrf(*dense_rankings)[:35]
            ranks["lexical-dense-fusion"]=rrf(ranks["dual-fields"],ranks["dense-fusion"],weights=[1,.75])[:35]
            ranks["lexical-dense-quota"]=interleave(ranks["dual-fields"],ranks["dense-fusion"])[:35]
        for dense in present:
            for k in (10,60):
                key=f"dual-fields+{dense}-rrf{k}"
                ranks[key]=rrf(ranks["dual-fields"],ranks[dense],weights=[1,.75],k=k)[:35]


def prepare_row(row):
    row["_known"] = {
        key: {name:(rank,score) for rank,(name,score) in enumerate(row["ranks"].get(key,[]),1)}
        for key in (*CANONICAL_META,*DENSE_POOLS)
    }
    row["_baseline"] = {hit["name"]:hit for hit in row["baseline"]}
    row["_stems"] = {AMPLIFIED.get(t,t) for t in row["terms"]}
    row["_options"] = {AMPLIFIED.get(t,t) for _,alts in row["options"] for t in alts}
    row["_route"] = route(row["prompt"])


def has_text_task(prompt):
    return bool(TEXT_TASK.search(prompt) and TEXT_OBJECT.search(prompt))


def feature_vector(row, name, kinds):
    values = []
    for order in row["_known"].values():
        rank, score = order.get(name,(0,0))
        top = next(iter(order.values()),(0,1))[1] or 1
        values += [1/rank if rank else 0, score/top if rank else 0, score]
    hit = row["_baseline"].get(name,{})
    tokens = set(name_words(name))
    wanted = row["_route"]
    direct = tokens & row["_stems"]
    converted = tokens & row["_options"]
    tech = (tokens & set(TECH)) - {"go"}  # Go alone is ambiguous in English.
    values += [
        len(direct), len(converted), len(tech & row["_stems"]), int(bool(tokens) and tokens <= row["_stems"]),
        int(kinds[name]=="agent"), int(kinds[name]=="command"), int(wanted==kinds[name]),
        int(wanted is not None), abs(hit.get("score",0)),
        hit.get("weighted",0), hit.get("matched",0), int(has_text_task(row["prompt"])),
    ]
    return values


def fit(train, kinds):
    intent = make_pipeline(
        FeatureUnion([
            ("chars", TfidfVectorizer(analyzer="char", ngram_range=(3,5), min_df=2, sublinear_tf=True)),
            ("words", TfidfVectorizer(ngram_range=(1,2), min_df=2, sublinear_tf=True)),
        ]),
        LogisticRegression(C=2,max_iter=300,class_weight="balanced"),
    )
    intent.fit([row["prompt"] for row in train],[bool(row["expect"]) for row in train])
    px, py = [], []
    for row in train:
        pool = list(dict.fromkeys(itertools.chain(
            (hit["name"] for hit in row["baseline"]),
            *(name_list(row["ranks"][key],16) for key in ("dual-fields","dual-bilingual","fields-typed")),
            *(name_list(row["ranks"][key],12) for key in DENSE_POOLS if key in row["ranks"]),
        )))
        px.extend(feature_vector(row,name,kinds) for name in pool)
        py.extend(name in row["expect"] for name in pool)
    ranker = LogisticRegression(C=0.05,max_iter=600,class_weight="balanced")
    ranker.fit(px,py)
    return intent, ranker


def keep_bm25(row, key, threshold=12, relative=.6):
    ranks = row["ranks"][key]
    return [name for name,score in ranks[:3] if score>=threshold and score>=relative*ranks[0][1]]


def compound_output(row, ranked, kinds, floor):
    prompt = row["prompt"]
    if row["_route"] is not None or not DOUBLE_ROUTE.search(prompt) or not re.search(
        r"\b(?:agent|agente|subagent|subagente|subagents)\b", prompt, re.I
    ):
        return []
    selected = []
    for kind in ("agent","skill"):
        hit = next((name for name,prob in ranked if kinds[name]==kind and prob>=floor), None)
        if hit:
            selected.append(hit)
    return selected if len(selected)==2 else []


def policies(row, kinds, intent_value, ranker, limit_to=None):
    names = [hit["name"] for hit in row["baseline"]]
    if limit_to is None:
        output = {"hook": names, "hook-rule": [] if has_text_task(row["prompt"]) else names}
    else:
        output = {key:([] if key=="hook-rule" and has_text_task(row["prompt"]) else names)
                  for key in ("hook","hook-rule") if key in limit_to}
    for key in ("bm25","fields","fields-no-sections","fields-bilingual","fields-typed"):
        for threshold in (10,12,15):
            policy = f"{key}-abs{threshold}"
            if limit_to is None or policy in limit_to:
                output[policy] = keep_bm25(row,key,threshold)
    type_signal = row["_route"]
    for key in ("fields", "fields-bilingual", "fields-typed"):
        for floor in (10,12,15):
            for policy in ("type-prefix","type-only"):
                policy_name=f"{key}-{policy}{floor}"
                if limit_to is not None and policy_name not in limit_to:
                    continue
                # Explicit type request selects a shortlist for that kind; the ordinary hook handles other prompts.
                out=list(names)
                if has_text_task(row["prompt"]):
                    out=[]
                elif type_signal:
                    options=[n for n,s in row["ranks"][key] if kinds[n]==type_signal and s>=floor]
                    if options:
                        if policy=="type-only":
                            out=options[:2]
                        else:
                            best=options[0]
                            out=[best,*(n for n in out if n!=best)][:5]
                output[policy_name]=out
    choices = ("bm25", "fields-typed", "dual-fields", "dual-bilingual","typed-mix",
               "dual-bilingual-translation", *(f"{b}+{d}" for b in ("dual-fields","fields-typed") for d in DENSE_POOLS))
    pending = {}
    known = set()
    for key in choices:
        if key in row["ranks"]:
            candidates = name_list(row["ranks"][key],20)
            # Route when user explicitly requested a type. Keep compound requests unfiltered.
            candidates = [n for n in candidates if not row["_route"] or kinds[n]==row["_route"]]
            pending[key]=candidates
            known.update(candidates)
    known = sorted(known)
    if known:
        probabilities = ranker.predict_proba([feature_vector(row,name,kinds) for name in known])[:,1]
        probs = dict(zip(known, probabilities))
    else:
        probs = {}
    for key, candidates in pending.items():
        ranked = sorted(((name,probs[name]) for name in candidates), key=lambda item:(-item[1],item[0]))
        for floor in ML_THRESHOLDS:
            selected = [name for name, prob in ranked if prob>=floor][:3]
            adaptive = [name for name, prob in ranked if prob>=floor and prob>=ranked[0][1]*0.8][:3]
            compound = compound_output(row,ranked,kinds,floor)
            for variant, out in (("rank",selected),("adaptive",adaptive),("compound",compound or adaptive)):
                prefix = f"{key}-{variant}{int(floor*100)}"
                for gate, blocked in (
                    ("off", False),
                    ("rule", has_text_task(row["prompt"])),
                    ("intent", intent_value < .5),
                    ("both", has_text_task(row["prompt"]) or intent_value < .5),
                ):
                    policy = f"{prefix}-{gate}"
                    if limit_to is None or policy in limit_to:
                        output[policy]=[] if blocked else out
        rescue_set = ("dual-fields","dual-bilingual","fields-typed","dual-bilingual-translation",
                      "dual-fields+e5-fields","dual-fields+e5-multifield","dual-fields+tool-fields","dual-fields+qwen-fields")
        if key not in rescue_set:
            continue
        for floor in (.65,.75,.85,.95):
            for mode in ("rescue","routed","boost"):
                policy = f"{key}-{mode}{int(floor*100)}"
                if limit_to is not None and policy not in limit_to:
                    continue
                out = list(names)
                eligible = [(name,prob) for name,prob in ranked if prob>=floor]
                if has_text_task(row["prompt"]):
                    out = []
                elif mode=="routed" and (group := compound_output(row,ranked,kinds,floor)):
                    out = group
                elif eligible:
                    best = eligible[0][0]
                    wanted = row["_route"]
                    if not out or (wanted and mode!="rescue" and not any(kinds[n]==wanted for n in out)):
                        out = [best,*out][:5]
                    elif mode=="boost" and best not in out and (wanted or intent_value>=.65):
                        out = [best,*out][:5]
                    elif mode=="routed" and wanted and best in out:
                        out = [best,*(n for n in out if n!=best)]
                output[policy] = out
    return output


def evaluation(cases, train, model_files, *, limit_to=None, include_pools=True):
    all_rows = [row for data in cases.values() for row in data]
    add_combinations([*train,*all_rows])
    for row in [*train,*all_rows]:
        prepare_row(row)
    kinds = record_map()
    intent, ranker = fit(train,kinds)
    pools = {}
    sel = {}
    predictions = {}
    for set_, rows in cases.items():
        scores = intent.predict_proba([row["prompt"] for row in rows])[:,1]
        runs = {}
        timings = []
        for row,p in zip(rows,scores):
            started = perf_counter()
            output = policies(row,kinds,p,ranker,limit_to)
            timings.append((perf_counter()-started)*1000)
            for key, listed in output.items():
                runs.setdefault(key,[]).append(listed)
        sel[set_] = {name:measure(rows, out, agent_only=(set_=="agent")) for name,out in runs.items()}
        if include_pools:
            pools[set_] = {key:{str(k):measure(rows,[name_list(row["ranks"][key],k) for row in rows],
                                                 pool=True,agent_only=False)
                               for k in (5,10,20,30)} for key in rows[0]["ranks"]}
        for group in ("skill","agent","command","multi"):
            ids = [i for i,row in enumerate(rows) if row.get("kind")==group]
            if ids:
                pool_group = [rows[i] for i in ids]
                sel[f"{set_}-{group}"] = {
                    name:measure(pool_group,[out[i] for i in ids]) for name,out in runs.items()
                }
        if limit_to:
            predictions[set_] = [{"prompt":row["prompt"],"expected":actual_groups(row),
                                  "kind":row.get("kind"),"outputs":{name:out[i] for name,out in runs.items()}}
                                 for i,row in enumerate(rows)]
        print(set_, "policies",len(runs),"batch loop p95 ms",round(float(np.percentile(timings,95)),2), flush=True)
    return {"pool":pools,"selection":sel,"embeddings":model_files,"predictions":predictions}


MODELS = {
    "lexical": (),
    "e5": ("e5-flat", "e5-fields"),
    "e5multi": ("e5-multifield", "e5-multifield-rrf"),
    "tool": ("tool-fields",),
    "qwen": ("qwen-fields",),
}


def mode_of(policy):
    for mode, fields in MODELS.items():
        if any("+"+field+"-" in policy for field in fields):
            return mode
    return "lexical"


def subset(cases, keys):
    selected=copy.deepcopy(cases)
    for rows in selected.values():
        for row in rows:
            row["ranks"]={key:rank for key,rank in row["ranks"].items()
                          if key not in DENSE_POOLS or key in keys}
    return selected


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--confirm",action="store_true")
    args.add_argument("--lexical-only",action="store_true")
    cfg = args.parse_args()
    train_cases, _ = load(False)
    testing, model_file = load(cfg.confirm)
    phase = ROOT/("02_confirm" if cfg.confirm else "01_screen")
    chosen = json.loads((phase/"shortlist.json").read_text()) if cfg.confirm else None
    if cfg.lexical_only:
        train_cases = subset(train_cases,())
        testing = subset(testing,())
        model_file = {}
    train = [row for key in TRAIN for row in train_cases[key]]
    result = evaluation(copy.deepcopy(testing),copy.deepcopy(train),model_file,limit_to=chosen)
    if not cfg.lexical_only:
        for mode, fields in MODELS.items():
            if mode!="lexical" and mode not in model_file:
                continue
            policies_for_mode = [policy for policy in result["selection"][next(iter(testing))]
                                 if mode_of(policy)==mode]
            if not policies_for_mode:
                continue
            isolated_train = subset(train_cases,fields)
            isolated = evaluation(subset(testing,fields),
                [r for key in TRAIN for r in isolated_train[key]], {}, limit_to=policies_for_mode,
                include_pools=False)
            for key,value in isolated["selection"].items():
                result["selection"][key].update(value)
            if chosen:
                for key,rows in isolated["predictions"].items():
                    for prev,cur in zip(result["predictions"][key],rows):
                        prev["outputs"].update(cur["outputs"])
    for set_,rows in result.pop("predictions").items():
        if chosen:
            (phase/f"predictions-{set_}.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2)+"\n")
    output = phase/("metrics-lexical.json" if cfg.lexical_only else "metrics.json")
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")


if __name__=="__main__":
    main()
