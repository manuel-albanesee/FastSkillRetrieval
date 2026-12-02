"""Unit tests for scripts/gate_eval.py with a fake embedder and scorer (no model, no network)."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("gate_eval", ROOT / "scripts" / "gate_eval.py")
ge = importlib.util.module_from_spec(spec)
sys.modules["gate_eval"] = ge
spec.loader.exec_module(ge)


def row(prompt, expect, names):
    return {"prompt": prompt, "trans": "", "expect": expect,
            "pool": [{"name": n, "desc": f"desc {n}", "bm25": -float(i)} for i, n in enumerate(names)]}


def fake_embed(texts):
    """Prompts mentioning 'tool' point along x, the others along y."""
    return [[1.0, 0.0] if "tool" in t else [0.0, 1.0] for t in texts]


def fake_scorer(pairs):
    return [1.0 if doc.split(":")[0] in q else 0.1 for q, doc in pairs]


def test_centroids_normalized_and_missing_class():
    cp, cn = ge.centroids([[3.0, 0.0], [1.0, 0.0], [0.0, 2.0]], [True, True, False])
    assert cp == [1.0, 0.0] and cn == [0.0, 1.0]
    assert ge.centroids([[1.0, 0.0]], [True])[1] is None
    assert ge.gate_scores([[1.0, 0.0]], cp, None) == [0.0]


def test_gate_scores_sign():
    assert ge.gate_scores([[1.0, 0.0], [0.0, 1.0]], [1.0, 0.0], [0.0, 1.0]) == [1.0, -1.0]


def test_pick_threshold_ties_go_low():
    # t=0.2 passes everything: 2-1=1; t=0.5 passes the two positives: 2; t=0.9: 1
    res = ge.pick_gate_threshold([0.9, 0.5, 0.2], [True, True, False])
    assert res == {"threshold": 0.5, "objective": 2}
    # all positives: the lowest threshold passes both (2) and wins
    assert ge.pick_gate_threshold([0.7, 0.1], [True, True])["threshold"] == 0.1
    # t=0.1 -> 1, t=0.4 -> 0, t=0.7 -> 1: tie, lowest wins
    res = ge.pick_gate_threshold([0.7, 0.4, 0.1], [True, False, True])
    assert res["objective"] == 1 and res["threshold"] == 0.1
    assert ge.pick_gate_threshold([0.3], [False])["threshold"] == float("inf")


def test_row_output_variants():
    r = row("x", ["c"], ["a", "b", "c"])
    sc = [0.1, 0.2, 0.9]
    assert ge.row_output("gate+rerank-top1", r, sc, True) == ["c"]
    assert ge.row_output("gate+rerank-top2", r, sc, True) == ["c", "b"]
    assert ge.row_output("gate+rerank-top3", r, sc, True) == ["c", "b", "a"]
    assert ge.row_output("gate+bm25-top3", r, sc, True) == ["a", "b", "c"]
    assert ge.row_output("gate+rerank-top2", r, sc, False) == []
    assert ge.row_output("rerank-top3", r, sc, False) == ["c", "b", "a"]


def test_gate_errors():
    rows = [row("p1", ["a"], ["a"]), row("p2", ["a"], ["a"]), row("n1", [], ["a"]), row("n2", [], ["a"])]
    err = ge.gate_errors(rows, [0.9, 0.1, 0.8, 0.0], 0.5)
    assert err == {"blocked_positives": ["p2"], "passed_negatives": ["n1"]}


def test_run_threshold_from_dev_and_blind_untouched():
    dev = {"split": "dev", "rows": [row("tool alpha", ["alpha"], ["beta", "alpha"]),
                                    row("tool alpha 2", ["alpha"], ["beta", "alpha"]),
                                    row("chat one", [], ["beta"]), row("chat two", [], ["beta"])]}
    blind = {"split": "holdout", "rows": [row("tool gamma", ["gamma"], ["delta", "gamma"]),
                                          row("chat zzz", [], ["delta"])]}
    res = ge.run(dev, blind, fake_embed, fake_scorer)
    assert res["auc"]["dev"] == 1.0 and res["auc"]["blind"] == 1.0
    b = res["blind"]
    assert b["gate+rerank-top1"]["named"] == 1 and b["gate+rerank-top1"]["r1"] == 1
    assert b["gate+rerank-top1"]["negNamed"] == 0
    assert b["rerank-top3"]["negNamed"] == 1  # no gate: the negative still gets names
    assert res["errors"]["blind"] == {"blocked_positives": [], "passed_negatives": []}
    text = ge.format_report(res)
    assert "gate AUC" in text and "[blind]" in text and "gate+bm25-top3" in text
