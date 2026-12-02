"""Unit tests for scripts/judge_eval.py with a fake scorer (no model, no network)."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("judge_eval", ROOT / "scripts" / "judge_eval.py")
je = importlib.util.module_from_spec(spec)
sys.modules["judge_eval"] = je
spec.loader.exec_module(je)


def row(prompt, expect, names, trans=""):
    return {"prompt": prompt, "trans": trans, "expect": expect,
            "pool": [{"name": n, "desc": f"desc {n}", "bm25": -float(i)} for i, n in enumerate(names)]}


def fake_scorer(pairs):
    """Score = 1.0 when the document name appears in the query, else 0.1 (plus a tiny rank-free constant)."""
    return [1.0 if doc.split(":")[0] in q else 0.1 for q, doc in pairs]


def test_doc_text_truncates_to_500():
    assert je.doc_text({"name": "a", "desc": "x" * 900}) == ("a: " + "x" * 900)[:500]
    assert je.doc_text({"name": "a", "desc": None}) == "a: "


def test_score_rows_aligns_and_uses_trans_with_fallback():
    rows = [row("alpha q", ["b"], ["a", "b"], trans="b please"), row("zzz", [], ["a"])]
    seen = []

    def spy(pairs):
        seen.extend(pairs)
        return [0.0] * len(pairs)

    out = je.score_rows(rows, spy, "trans")
    assert [len(x) for x in out] == [2, 1]
    assert seen[0][0] == "b please" and seen[2][0] == "zzz"  # missing trans falls back to the prompt


def test_outputs_and_ties():
    r = row("q", ["c"], ["a", "b", "c", "d"])
    scores = [0.5, 0.5, 0.9, 0.1]
    assert je.output_bm25_top3(r) == ["a", "b", "c"]
    assert je.output_rerank_top3(r, scores) == ["c", "a", "b"]  # tie a/b keeps bm25 order
    assert je.output_threshold(r, scores, 0.5) == ["c", "a", "b"]
    assert je.output_threshold(r, scores, 0.6) == ["c"]
    assert je.output_threshold(r, scores, 2.0) == []
    assert len(je.output_threshold(r, [0.9] * 4, 0.0)) == 3  # max 3


def test_metrics_semantics():
    rows = [{"expect": ["a"], "output": ["x", "a"]}, {"expect": ["a"], "output": []},
            {"expect": [], "output": ["x"]}, {"expect": [], "output": []}]
    m = je.metrics(rows)
    assert (m["positives"], m["negatives"], m["named"], m["r1"]) == (2, 2, 1, 0)
    assert m["mrr"] == 0.25 and m["noise"] == 2 and m["negNamed"] == 1


def test_pick_threshold_maximizes_and_ties_go_high():
    rows = [row("a", ["a"], ["a", "b"]), row("none", [], ["b"])]
    scores = [[0.9, 0.2], [0.5, ]]
    # t=0.9: pos named, neg empty -> 1; t=0.5: pos named, neg named -> 0; t=inf: 0
    res = je.pick_threshold(rows, scores)
    assert res == {"threshold": 0.9, "objective": 1}
    # all-equal objective: nothing beats naming nothing -> highest candidate (inf)
    rows2 = [row("none", [], ["b"])]
    assert je.pick_threshold(rows2, [[0.3]])["threshold"] == float("inf")


def test_run_fixes_threshold_on_dev_only():
    dev = {"split": "dev", "rows": [row("alpha", ["alpha"], ["beta", "alpha"]), row("nothing", [], ["beta"])]}
    blind = {"split": "holdout", "rows": [row("gamma", ["gamma"], ["delta", "gamma"]), row("zzz", [], ["delta"])]}
    res = je.run(dev, blind, fake_scorer)
    assert res["thresholds"]["rerank-thr"] == 1.0
    assert res["dev"]["rerank-thr"]["named"] == 1 and res["dev"]["rerank-thr"]["negNamed"] == 0
    assert res["blind"]["rerank-thr"]["named"] == 1 and res["blind"]["rerank-thr"]["r1"] == 1
    assert res["blind"]["rerank-thr"]["negNamed"] == 0
    assert res["blind"]["bm25-top3"]["negNamed"] == 1
    text = je.format_report(res)
    assert "[dev]" in text and "[blind]" in text and "rerank-thr-trans" in text
