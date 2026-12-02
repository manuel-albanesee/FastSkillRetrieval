"""Export the experiment's TF-IDF logistic model for dependency-free Node inference.

Run with scikit-learn 1.8.0 and the frozen abstention diagnostic JSON. Export only
weights and provenance hashes. The calibration cohort selects the threshold.
"""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline


def export(source):
    raw = source.read_bytes()
    rows = json.loads(raw)["rows"]
    train = [r for r in rows if r["cohort"] == "history"]
    calibration = [r for r in rows if r["cohort"] == "previous-48"]
    if not train or not calibration:
        raise ValueError("Both history and calibration cohorts are required")
    features = FeatureUnion([
        ("word", TfidfVectorizer(ngram_range=(1, 2), strip_accents="unicode")),
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), strip_accents="unicode")),
    ])
    estimator = Pipeline([
        ("features", features),
        ("model", LogisticRegression(solver="liblinear", C=1, random_state=0)),
    ])
    estimator.fit([r["prompt"] for r in train], [bool(r["groups"]) for r in train])
    scores = estimator.predict_proba([r["prompt"] for r in calibration])[:, 1]
    # Preserve every group the router found on calibration. Among equivalent
    # thresholds keep the least aggressive one, as in the paired experiment.
    thresholds = [0.0, *(float(np.nextafter(p, np.inf)) for p in set(scores))]
    legal = []
    for threshold in thresholds:
        removed = [r for r, score in zip(calibration, scores, strict=True) if score < threshold]
        if any(set(g).intersection(r["B"]["names"]) for r in removed for g in r["groups"]):
            continue
        legal.append((sum(bool(r["B"]["names"]) and not r["groups"] for r in removed), threshold))
    threshold = min(legal, key=lambda x: (-x[0], x[1]))[1]
    linear = estimator.named_steps["model"]
    offset = 0
    vocabularies = {}
    for kind, vectorizer in features.transformer_list:
        vocabularies[kind] = {
            term: [float(vectorizer.idf_[i]), float(linear.coef_[0][offset + i])]
            for term, i in sorted(vectorizer.vocabulary_.items())
        }
        offset += len(vectorizer.vocabulary_)
    return {
        "version": 1,
        "training_sha256": hashlib.sha256(raw).hexdigest(),
        "threshold": threshold,
        "intercept": float(linear.intercept_[0]),
        **vocabularies,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("diagnostic", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(export(args.diagnostic), ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
