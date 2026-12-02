"""Offline prototype: an e5 intent gate in front of the phase-3 reranker. The gate decides whether to name tools
at all, the reranker decides which ones.

Usage: python scripts/gate_eval.py <dev_dump> <blind_dump> [--json out]

Gate score = cos(q, centroid positives) - cos(q, centroid negatives), vectors normalized. On dev the score is
leave-one-out; on blind the centroids use the whole dev. The threshold comes from the dev LOO scores only and is
applied unchanged to blind. Models are loaded only in main(); every other function is pure (embed and scorer
callables are injected).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e5_rrf_proto as e5  # noqa: E402
import judge_eval as je  # noqa: E402

VARIANTS = ("gate+rerank-top1", "gate+rerank-top2", "gate+rerank-top3", "gate+bm25-top3", "rerank-top3")


def _normed(v):
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n > 0 else list(v)


def centroids(qvecs, is_positive):
    """Normalized centroids (positives, negatives); None for an empty class."""
    out = []
    for cls in (True, False):
        vs = [q for q, p in zip(qvecs, is_positive) if p == cls]
        if not vs:
            out.append(None)
            continue
        out.append(_normed([sum(col) for col in zip(*vs)]))
    return tuple(out)


def gate_scores(qvecs, c_pos, c_neg):
    """cos(q, c_pos) - cos(q, c_neg) for normalized vectors; 0 when a centroid is missing."""
    if c_pos is None or c_neg is None:
        return [0.0] * len(qvecs)
    return [e5._dot(q, c_pos) - e5._dot(q, c_neg) for q in qvecs]


def pick_gate_threshold(scores, is_positive):
    """Maximize (positives passed) - (negatives passed), pass = score >= t. Candidates: observed scores and +inf.
    Ties go to the lowest threshold (favors recall). Dev LOO scores only."""
    candidates = sorted(set(scores) | {float("inf")})  # ascending, strict > keeps the lowest on ties
    best_t, best_obj = None, None
    for t in candidates:
        obj = sum((1 if p else -1) for s, p in zip(scores, is_positive) if s >= t)
        if best_obj is None or obj > best_obj:
            best_t, best_obj = t, obj
    return {"threshold": best_t, "objective": best_obj}


def row_output(variant, row, scores, passed):
    if variant == "rerank-top3":
        return je.output_rerank_top3(row, scores)
    if not passed:
        return []
    if variant == "gate+bm25-top3":
        return je.output_bm25_top3(row)
    k = int(variant.rsplit("top", 1)[1])
    return [n for n, _ in je.ranked(row, scores)[:k]]


def evaluate(rows, rerank_scores, gscores, threshold):
    outs = {v: [] for v in VARIANTS}
    for r, sc, g in zip(rows, rerank_scores, gscores):
        passed = g >= threshold
        for v in VARIANTS:
            outs[v].append({"expect": r["expect"], "output": row_output(v, r, sc, passed)})
    return {v: je.metrics(o) for v, o in outs.items()}


def gate_errors(rows, gscores, threshold):
    """Prompts blocked although positive, and prompts let through although negative."""
    blocked = [r["prompt"] for r, g in zip(rows, gscores) if r["expect"] and g < threshold]
    passed = [r["prompt"] for r, g in zip(rows, gscores) if not r["expect"] and g >= threshold]
    return {"blocked_positives": blocked, "passed_negatives": passed}


def split_auc(rows, gscores):
    return e5.auc([g for r, g in zip(rows, gscores) if r["expect"]],
                  [g for r, g in zip(rows, gscores) if not r["expect"]])


def run(dev, blind, embed, scorer):
    """embed: list of texts -> list of normalized vectors. scorer: as in judge_eval."""
    dev_rows, blind_rows = dev["rows"], blind["rows"]
    dev_pos = [bool(r["expect"]) for r in dev_rows]
    dq = [list(map(float, v)) for v in embed(["query: " + r["prompt"] for r in dev_rows])]
    bq = [list(map(float, v)) for v in embed(["query: " + r["prompt"] for r in blind_rows])]
    dev_g = e5.intent_scores(dq, dev_pos)
    c_pos, c_neg = centroids(dq, dev_pos)
    blind_g = gate_scores(bq, c_pos, c_neg)
    th = pick_gate_threshold(dev_g, dev_pos)
    t = th["threshold"]
    dev_rs = je.score_rows(dev_rows, scorer, "prompt")
    blind_rs = je.score_rows(blind_rows, scorer, "prompt")
    return {"threshold": t, "dev-objective": th["objective"],
            "auc": {"dev": split_auc(dev_rows, dev_g), "blind": split_auc(blind_rows, blind_g)},
            "dev": evaluate(dev_rows, dev_rs, dev_g, t),
            "blind": evaluate(blind_rows, blind_rs, blind_g, t),
            "errors": {"dev": gate_errors(dev_rows, dev_g, t), "blind": gate_errors(blind_rows, blind_g, t)}}


def format_report(result):
    def f(x):
        return "n/a" if x is None else f"{x:.3f}"

    lines = [f"gate threshold (fixed on dev LOO): {result['threshold']}  dev objective {result['dev-objective']}",
             f"gate AUC: dev (LOO) {f(result['auc']['dev'])}  blind {f(result['auc']['blind'])}"]
    for split in ("dev", "blind"):
        lines.append(f"[{split}] variant  named  R@1  MRR  noise  negNamed")
        for v, m in result[split].items():
            lines.append(f"{v}  {m['named']}/{m['positives']}  {m['r1']}  {m['mrr']:.3f}  {m['noise']}  {m['negNamed']}/{m['negatives']}")
    err = result["errors"]["blind"]
    lines.append(f"blind positives blocked by the gate ({len(err['blocked_positives'])}):")
    lines += [f"  - {p}" for p in err["blocked_positives"]]
    lines.append(f"blind negatives let through ({len(err['passed_negatives'])}):")
    lines += [f"  - {p}" for p in err["passed_negatives"]]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("dev_dump")
    ap.add_argument("blind_dump")
    ap.add_argument("--json", dest="json_out")
    args = ap.parse_args(argv)
    dev, blind = je.load_dump(args.dev_dump), je.load_dump(args.blind_dump)
    if dev.get("split") != "dev" or blind.get("split") != "holdout":
        print(f"expected dev then holdout dumps, got {dev.get('split')!r} and {blind.get('split')!r}", file=sys.stderr)
        return 2
    model = e5.load_model()
    result = run(dev, blind, lambda texts: e5.embed_texts(model, texts).tolist(), je.make_scorer())
    print(format_report(result))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(result, indent=1), encoding="utf8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
