"""Offline prototype: multilingual-e5-small + RRF fusion with FTS5 and abstention signals (dev split only).

Usage: python scripts/e5_rrf_proto.py <dump.json> [--cache <dir>] [--json <out>]

Reads a dump produced by scripts/e5_rrf_dump.cjs; does not touch the hook or the index.
The model is loaded only in main() (via embed_texts), so every other function is pure and testable.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path

MODEL = "intfloat/multilingual-e5-small"
RRF_KS = (20, 40, 60)
FTS_TOP = 30
UNION_TOP = 15
SIGNALS = ("s1", "z1", "margin", "intent")
THRESHOLD_VARIANT = "rrf-k40"


class SplitError(ValueError):
    """Raised when the dump is not the dev split."""


def load_dump(path):
    with open(path, encoding="utf8") as fh:
        data = json.load(fh)
    return validate_dump(data)


def validate_dump(data):
    if data.get("split") != "dev":
        raise SplitError(f"refusing split {data.get('split')!r}: only dev is allowed")
    for key in ("catalog", "rows"):
        if not isinstance(data.get(key), list):
            raise ValueError(f"dump missing list {key!r}")
    return data


# ---------------------------------------------------------------- pure functions

def rrf_scores(lists, k, weights=None):
    """Weighted reciprocal rank fusion; a document absent from a list gets no contribution."""
    weights = weights or [1.0] * len(lists)
    scores = {}
    for lst, w in zip(lists, weights):
        for rank, name in enumerate(lst, start=1):
            scores[name] = scores.get(name, 0.0) + w / (k + rank)
    return scores


def rrf(lists, k, weights=None):
    """Fused ranking as a list of names, best first (ties keep first-seen order)."""
    scores = rrf_scores(lists, k, weights)
    first = {}
    for lst in lists:
        for name in lst:
            first.setdefault(name, len(first))
    return sorted(scores, key=lambda n: (-scores[n], first[n]))


def rank_of(expect, output):
    for i, name in enumerate(output):
        if name in expect:
            return i + 1
    return 0


def metrics(rows):
    """rows: dicts with `expect` and `output` (names). Same semantics as measure() in hook_eval.cjs."""
    positives = [r for r in rows if r["expect"]]
    named = r1 = r3 = noise = neg_named = 0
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
        if 0 < rk <= 3:
            r3 += 1
    n = len(positives)
    return {"positives": n, "negatives": len(rows) - n, "named": named, "r1": r1, "r3": r3,
            "mrr": rr / n if n else 0.0, "noise": noise, "negNamed": neg_named}


def abstention_signals(sims):
    """s1, z1 = (s1 - mean) / std, margin = s1 - s10 from the cosines over the whole catalog."""
    vals = sorted((float(s) for s in sims), reverse=True)
    if not vals:
        return {"s1": 0.0, "z1": 0.0, "margin": 0.0}
    mean = sum(vals) / len(vals)
    std = math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals))
    s1 = vals[0]
    s10 = vals[9] if len(vals) >= 10 else vals[-1]
    return {"s1": s1, "z1": (s1 - mean) / std if std > 0 else 0.0, "margin": s1 - s10}


def auc(pos, neg):
    """P(pos > neg) + 0.5 P(tie); None when a class is empty."""
    if not pos or not neg:
        return None
    wins = 0.0
    for p in pos:
        for n in neg:
            wins += 1.0 if p > n else 0.5 if p == n else 0.0
    return wins / (len(pos) * len(neg))


def best_threshold(values, is_positive, found):
    """Abstain when value < t. t = lowest value among positives found by the reference variant, so none of
    them is lost; reports how many negatives are excluded. Calibrated on dev only."""
    keep = [v for v, p, f in zip(values, is_positive, found) if p and f]
    if not keep:
        return {"threshold": None, "lost": 0, "excluded": 0, "negatives": sum(1 for p in is_positive if not p)}
    t = min(keep)
    lost = sum(1 for v, p, f in zip(values, is_positive, found) if p and f and v < t)
    excluded = sum(1 for v, p in zip(values, is_positive) if not p and v < t)
    return {"threshold": t, "lost": lost, "excluded": excluded, "negatives": sum(1 for p in is_positive if not p)}


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _norm(v):
    n = math.sqrt(_dot(v, v))
    return [x / n for x in v] if n > 0 else list(v)


def intent_scores(qvecs, is_positive):
    """Leave-one-out cos(q, centroid positives) - cos(q, centroid negatives); 0 when a class is empty."""
    dim = len(qvecs[0]) if qvecs else 0
    sums = {True: [0.0] * dim, False: [0.0] * dim}
    counts = {True: 0, False: 0}
    for q, p in zip(qvecs, is_positive):
        counts[p] += 1
        sums[p] = [a + b for a, b in zip(sums[p], q)]
    out = []
    for q, p in zip(qvecs, is_positive):
        cs = {}
        for cls in (True, False):
            c = sums[cls]
            n = counts[cls]
            if cls == p:
                c = [a - b for a, b in zip(c, q)]
                n -= 1
            cs[cls] = _norm(c) if n > 0 else None
        if cs[True] is None or cs[False] is None:
            out.append(0.0)
        else:
            out.append(_dot(q, cs[True]) - _dot(q, cs[False]))
    return out


def rank_by_cosine(names, sims):
    order = sorted(range(len(names)), key=lambda i: (-float(sims[i]), i))
    return [names[i] for i in order]


def variant_rankings(row, names, sims):
    """Full ranked name lists per variant for one row."""
    e5 = rank_by_cosine(names, sims)
    fts = [h["name"] for h in row["fts"]][:FTS_TOP]
    top_e5 = e5[:FTS_TOP]
    out = {"base": list(row["hits"]), "e5": e5}
    for k in RRF_KS:
        out[f"rrf-k{k}"] = rrf([fts, top_e5], k)
    keep = set(fts[:UNION_TOP]) | set(e5[:UNION_TOP])
    out["union15-e5"] = [n for n in e5 if n in keep]
    return out


def analyze(dump, cat_emb, q_emb):
    """cat_emb/q_emb: L2-normalized vectors (rows aligned with catalog / rows). Returns summary and per-row data."""
    names = [c["name"] for c in dump["catalog"]]
    rows = dump["rows"]
    is_pos = [bool(r["expect"]) for r in rows]
    per_row = []
    outputs = {}  # (variant, cut) -> list of row dicts for metrics()
    for r, q in zip(rows, q_emb):
        sims = [_dot(q, c) for c in cat_emb]
        ranked = variant_rankings(r, names, sims)
        sig = abstention_signals(sims)
        entry = {"prompt": r["prompt"], "expect": r["expect"], "ranks": {}, "signals": sig}
        for var, lst in ranked.items():
            for cut, n in (("matched", len(r["hits"])), ("top3", 3)):
                out = lst[:n]
                outputs.setdefault((var, cut), []).append({"expect": r["expect"], "output": out})
                if cut == "top3":
                    entry["ranks"][var] = rank_of(r["expect"], lst[:3])
        per_row.append(entry)
    for e, v in zip(per_row, intent_scores(q_emb, is_pos)):
        e["signals"]["intent"] = v
    table = {f"{var}/{cut}": metrics(rs) for (var, cut), rs in outputs.items()}
    found = [e["ranks"][THRESHOLD_VARIANT] > 0 for e in per_row]
    signals = {}
    for s in SIGNALS:
        vals = [e["signals"][s] for e in per_row]
        signals[s] = {"auc": auc([v for v, p in zip(vals, is_pos) if p], [v for v, p in zip(vals, is_pos) if not p]),
                      **best_threshold(vals, is_pos, found)}
    return {"variants": table, "signals": signals, "rows": per_row}


# ---------------------------------------------------------------- model (main only)

def cache_key(model, catalog):
    h = hashlib.sha256()
    h.update(model.encode("utf8"))
    for c in catalog:
        h.update(b"\0" + c["name"].encode("utf8") + b"\0" + c["desc"].encode("utf8"))
    return h.hexdigest()


def embed_texts(model, texts):
    return model.encode(texts, normalize_embeddings=True, show_progress_bar=False)


def load_model():
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    from sentence_transformers import SentenceTransformer  # lazy: tests never load the model
    return SentenceTransformer(MODEL)


def format_report(result, n_rows):
    lines = [f"split dev, rows {n_rows}", "variant/cut  named  R@1  R@3  MRR  noise  negNamed"]
    for key, m in result["variants"].items():
        lines.append(f"{key}  {m['named']}/{m['positives']}  {m['r1']}  {m['r3']}  {m['mrr']:.3f}  {m['noise']}  {m['negNamed']}/{m['negatives']}")
    lines.append(f"signal  AUC  threshold  lost  excluded  (threshold calibrated on dev only, reference {THRESHOLD_VARIANT}/top3)")
    for s, d in result["signals"].items():
        a = "n/a" if d["auc"] is None else f"{d['auc']:.3f}"
        t = "n/a" if d["threshold"] is None else f"{d['threshold']:.4f}"
        lines.append(f"{s}  {a}  {t}  {d['lost']}  {d['excluded']}/{d['negatives']}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("dump")
    ap.add_argument("--cache")
    ap.add_argument("--json", dest="json_out")
    args = ap.parse_args(argv)
    try:
        dump = load_dump(args.dump)
    except SplitError as e:
        print(str(e), file=sys.stderr)
        return 2
    import numpy as np
    cache_dir = Path(args.cache) if args.cache else Path(args.dump).resolve().parent
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"e5_catalog_{cache_key(MODEL, dump['catalog'])}.npy"
    model = None
    if cache_file.exists():
        cat_emb = np.load(cache_file)
    else:
        model = load_model()
        cat_emb = embed_texts(model, ["passage: " + c["desc"] for c in dump["catalog"]])
        np.save(cache_file, cat_emb)
    model = model or load_model()
    q_emb = embed_texts(model, ["query: " + r["prompt"] for r in dump["rows"]])
    result = analyze(dump, cat_emb.tolist(), q_emb.tolist())
    print(format_report(result, len(dump["rows"])))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(result, indent=1), encoding="utf8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
