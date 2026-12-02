"""Run the branch's model experiments using pinned quantized ONNX exports."""
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

phase = Path(__file__).resolve().parent
root = phase.parents[2]
sys.path.insert(0, str(root / "scripts"))
import e5_rrf_proto as e5
import gate_eval as gate
import judge_eval as judge


class Model:
    def __init__(self, path):
        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        self.tokenizer.enable_truncation(max_length=256)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(path / "model.onnx"), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.inputs = {i.name for i in self.session.get_inputs()}

    def run(self, texts, *, embed=False):
        for start in range(0, len(texts), 16):
            batch = self.tokenizer.encode_batch(list(texts[start:start+16]))
            inputs = {
                "input_ids": np.array([x.ids for x in batch], dtype=np.int64),
                "attention_mask": np.array([x.attention_mask for x in batch], dtype=np.int64),
                "token_type_ids": np.array([x.type_ids for x in batch], dtype=np.int64),
            }
            scores = self.session.run(None, {k: v for k, v in inputs.items() if k in self.inputs})[0]
            if embed:
                mask = inputs["attention_mask"][..., None]
                pooled = (scores * mask).sum(axis=1) / mask.sum(axis=1)
                scores = pooled / np.linalg.norm(pooled, axis=-1, keepdims=True)
            yield scores

    def embed(self, texts):
        return np.concatenate(list(self.run(texts, embed=True)))

    def score(self, pairs):
        if not pairs:
            return []
        return np.concatenate(list(self.run(pairs))).reshape(-1)


def time_block(fn, name):
    start = perf_counter()
    value = fn()
    print(f"{name} seconds {perf_counter() - start:.3f}", flush=True)
    return value


def main():
    base = phase.parent / "00_baseline"
    embedder = time_block(lambda: Model(phase / "models/e5"), "e5 setup")
    cross = time_block(lambda: Model(phase / "models/cross"), "cross setup")
    catalog = e5.load_dump(base / "e5-dev.json")
    cat_emb = time_block(lambda: embedder.embed(["passage: " + c["desc"] for c in catalog["catalog"]]), "e5 catalog")
    q_emb = embedder.embed(["query: " + r["prompt"] for r in catalog["rows"]])
    rrf = e5.analyze(catalog, cat_emb.tolist(), q_emb.tolist())
    print(e5.format_report(rrf, len(catalog["rows"])), flush=True)

    dev = judge.load_dump(base / "pool-dev.json")["rows"]
    replay = judge.load_dump(base / "pool.json")["rows"]
    judge_scores = {}
    for key, rows in (("dev", dev), ("replay", replay)):
        judge_scores[key] = {}
        for prompt_type in ("prompt", "trans"):
            judge_scores[key][prompt_type] = time_block(
                lambda: judge.score_rows(rows, cross.score, prompt_type), f"cross {key}/{prompt_type}"
            )
    d, r = judge_scores["dev"], judge_scores["replay"]
    th = {key: judge.pick_threshold(dev, scores)["threshold"] for key, scores in d.items()}
    judges = {
        "thresholds": th,
        "dev": judge.evaluate(dev, d["prompt"], d["trans"], th["prompt"], th["trans"]),
        "replay": judge.evaluate(replay, r["prompt"], r["trans"], th["prompt"], th["trans"]),
    }
    dvec = embedder.embed(["query: " + row["prompt"] for row in dev])
    rvec = embedder.embed(["query: " + row["prompt"] for row in replay])
    dev_positive = [bool(row["expect"]) for row in dev]
    ds = e5.intent_scores(dvec.tolist(), dev_positive)
    rs = gate.gate_scores(rvec.tolist(), *gate.centroids(dvec.tolist(), dev_positive))
    t = gate.pick_gate_threshold(ds, dev_positive)["threshold"]
    gated = {
        "threshold": t,
        "auc": {"dev": gate.split_auc(dev, ds), "replay": gate.split_auc(replay, rs)},
        "dev": gate.evaluate(dev, d["prompt"], ds, t),
        "replay": gate.evaluate(replay, r["prompt"], rs, t),
    }
    prompts = [(row["prompt"], judge.doc_text(doc)) for row in replay[:20] for doc in row["pool"]]
    times = []
    for start in range(0, len(prompts), 20):
        before = perf_counter()
        cross.score(prompts[start:start+20])
        times.append((perf_counter() - before) * 1000)
    report = {
        "judges": judges, "gated": gated,
        "reranker_warm_ms": {"n": len(times), "p50": float(np.median(times)), "p95": float(np.percentile(times, 95))},
        "rrf": rrf,
    }
    (phase / "neural-results.json").write_text(json.dumps(report, indent=2, allow_nan=False, default=float) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "rrf"}, indent=2))


if __name__ == "__main__":
    main()
