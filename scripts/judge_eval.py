"""Offline prototype of retrieval phase 2: a cross-encoder reranks the top-20 bm25 candidates and decides which to name (0-3).

Usage: python scripts/judge_eval.py <dev_dump> <blind_dump> [--json out]

Dumps come from `scripts/recall_at_k.cjs --dump`. The threshold is fixed on the dev dump only and applied unchanged
to the blind dump. The model is loaded only in main(); every other function is pure and takes a scorer callable
(list of (query, document) pairs -> list of scores).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
DOC_CHARS = 500
MAX_NAMED = 3
VARIANTS = ("bm25-top3", "rerank-top3", "rerank-thr", "rerank-thr-trans")


def load_dump(path):
    with open(path, encoding="utf8") as fh:
        data = json.load(fh)
    if not isinstance(data.get("rows"), list):
        raise ValueError(f"dump {path!r} missing list 'rows'")
    return data


def doc_text(cand):
    return f"{cand['name']}: {cand.get('desc') or ''}"[:DOC_CHARS]


def query_of(row, key):
    """key 'prompt' or 'trans'; falls back to the prompt when the translation is missing."""
    return row.get(key) or row["prompt"]


def score_rows(rows, scorer, key):
    """Per row, the cross-encoder score of each pool candidate, aligned with row['pool']. One scorer call."""
    pairs, spans = [], []
    for r in rows:
        q = query_of(r, key)
        start = len(pairs)
        pairs.extend((q, doc_text(c)) for c in r["pool"])
        spans.append((start, len(pairs)))
    flat = [float(s) for s in scorer(pairs)] if pairs else []
    if len(flat) != len(pairs):
        raise ValueError("scorer returned a wrong number of scores")
    return [flat[a:b] for a, b in spans]


def ranked(row, scores):
    """(name, score) sorted by score descending; ties keep the bm25 order."""
    items = [(c["name"], s) for c, s in zip(row["pool"], scores)]
    return sorted(items, key=lambda x: -x[1])


def output_bm25_top3(row):
    return [c["name"] for c in row["pool"][:MAX_NAMED]]


def output_rerank_top3(row, scores):
    return [n for n, _ in ranked(row, scores)[:MAX_NAMED]]


def output_threshold(row, scores, t):
    return [n for n, s in ranked(row, scores) if s >= t][:MAX_NAMED]


def rank_of(expect, output):
    for i, name in enumerate(output):
        if name in expect:
            return i + 1
    return 0


def metrics(rows):
    """rows: dicts with `expect` and `output`. Same semantics as measure() in hook_eval.cjs."""
    positives = [r for r in rows if r["expect"]]
    named = r1 = noise = neg_named = 0
    rr = 0.0
    for r in rows:
        rk = rank_of(r["expect"], r["output"])
        unexpected = sum(1 for n in r["output"] if n not in r["expect"])
        noise += unexpected
        if not r["expect"]:
            if unexpected:
                neg_named += 1
            continue
        if rk:
            named += 1
            rr += 1.0 / rk
        if rk == 1:
            r1 += 1
    n = len(positives)
    return {"positives": n, "negatives": len(rows) - n, "named": named, "r1": r1,
            "mrr": rr / n if n else 0.0, "noise": noise, "negNamed": neg_named}


def pick_threshold(rows, all_scores):
    """Value maximizing (positives with the expected tool named) - (negatives with at least one name).
    Candidates are the observed scores plus +inf (name nothing); ties go to the highest threshold. Dev only."""
    candidates = sorted({s for sc in all_scores for s in sc} | {float("inf")}, reverse=True)
    best_t, best_obj = None, None
    for t in candidates:  # descending, so strict > keeps the highest on ties
        obj = 0
        for r, sc in zip(rows, all_scores):
            out = output_threshold(r, sc, t)
            if r["expect"]:
                obj += 1 if rank_of(r["expect"], out) else 0
            elif out:
                obj -= 1
        if best_obj is None or obj > best_obj:
            best_t, best_obj = t, obj
    return {"threshold": best_t, "objective": best_obj}


def evaluate(rows, scores_prompt, scores_trans, t_prompt, t_trans):
    """Metrics per variant for one split given thresholds."""
    outs = {v: [] for v in VARIANTS}
    for r, sp, st in zip(rows, scores_prompt, scores_trans):
        e = r["expect"]
        outs["bm25-top3"].append({"expect": e, "output": output_bm25_top3(r)})
        outs["rerank-top3"].append({"expect": e, "output": output_rerank_top3(r, sp)})
        outs["rerank-thr"].append({"expect": e, "output": output_threshold(r, sp, t_prompt)})
        outs["rerank-thr-trans"].append({"expect": e, "output": output_threshold(r, st, t_trans)})
    return {v: metrics(o) for v, o in outs.items()}


def run(dev, blind, scorer):
    """Thresholds from dev only, applied unchanged to blind."""
    dev_rows, blind_rows = dev["rows"], blind["rows"]
    dp, dt = score_rows(dev_rows, scorer, "prompt"), score_rows(dev_rows, scorer, "trans")
    bp, bt = score_rows(blind_rows, scorer, "prompt"), score_rows(blind_rows, scorer, "trans")
    tp = pick_threshold(dev_rows, dp)
    tt = pick_threshold(dev_rows, dt)
    return {"thresholds": {"rerank-thr": tp["threshold"], "rerank-thr-trans": tt["threshold"],
                           "dev-objective": {"rerank-thr": tp["objective"], "rerank-thr-trans": tt["objective"]}},
            "dev": evaluate(dev_rows, dp, dt, tp["threshold"], tt["threshold"]),
            "blind": evaluate(blind_rows, bp, bt, tp["threshold"], tt["threshold"])}


def format_report(result):
    lines = []
    th = result["thresholds"]
    lines.append(f"thresholds (fixed on dev): rerank-thr {th['rerank-thr']}  rerank-thr-trans {th['rerank-thr-trans']}")
    for split in ("dev", "blind"):
        lines.append(f"[{split}] variant  named  R@1  MRR  noise  negNamed")
        for v, m in result[split].items():
            lines.append(f"{v}  {m['named']}/{m['positives']}  {m['r1']}  {m['mrr']:.3f}  {m['noise']}  {m['negNamed']}/{m['negatives']}")
    return "\n".join(lines)


def make_scorer():
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    from sentence_transformers import CrossEncoder  # lazy: tests never load the model
    model = CrossEncoder(MODEL)
    return lambda pairs: [float(s) for s in model.predict([list(p) for p in pairs], show_progress_bar=False)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("dev_dump")
    ap.add_argument("blind_dump")
    ap.add_argument("--json", dest="json_out")
    args = ap.parse_args(argv)
    dev, blind = load_dump(args.dev_dump), load_dump(args.blind_dump)
    if dev.get("split") != "dev" or blind.get("split") != "holdout":
        print(f"expected dev then holdout dumps, got {dev.get('split')!r} and {blind.get('split')!r}", file=sys.stderr)
        return 2
    result = run(dev, blind, make_scorer())
    print(format_report(result))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(result, indent=1), encoding="utf8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
