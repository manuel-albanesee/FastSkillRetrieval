"""Unit tests for scripts/e5_rrf_proto.py on synthetic data (no model, no network, no real index)."""
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("e5_rrf_proto", ROOT / "scripts" / "e5_rrf_proto.py")
proto = importlib.util.module_from_spec(spec)
sys.modules["e5_rrf_proto"] = proto
spec.loader.exec_module(proto)


def test_rrf_values_and_order_for_different_k():
    lists = [["a", "b", "c"], ["c", "d"]]
    s1 = proto.rrf_scores(lists, 1)
    assert s1["a"] == pytest.approx(1 / 2)
    assert s1["c"] == pytest.approx(1 / 4 + 1 / 2)
    assert s1["d"] == pytest.approx(1 / 3)
    assert proto.rrf(lists, 1) == ["c", "a", "b", "d"]  # b/d tie keeps first-seen order
    s60 = proto.rrf_scores(lists, 60)
    assert s60["a"] == pytest.approx(1 / 61)
    assert s60["c"] == pytest.approx(1 / 63 + 1 / 61)


def test_rrf_document_in_one_list_only_and_weights():
    scores = proto.rrf_scores([["a"], ["b", "a"]], 40)
    assert scores["b"] == pytest.approx(1 / 41)
    assert scores["a"] == pytest.approx(1 / 41 + 1 / 42)
    assert proto.rrf([["a"], ["b"]], 40, weights=[1, 2]) == ["b", "a"]


def test_metrics_match_hook_eval_semantics():
    rows = [
        {"expect": ["x"], "output": ["a", "x"]},   # rank 2, noise 1
        {"expect": ["y"], "output": ["y"]},        # rank 1
        {"expect": ["z"], "output": []},           # not named
        {"expect": [], "output": ["a", "b"]},      # negative with names, noise 2
        {"expect": [], "output": []},              # negative, abstained
    ]
    m = proto.metrics(rows)
    assert (m["positives"], m["negatives"]) == (3, 2)
    assert (m["named"], m["r1"], m["r3"]) == (2, 1, 2)
    assert m["mrr"] == pytest.approx((0.5 + 1.0) / 3)
    assert m["noise"] == 3
    assert m["negNamed"] == 1
    assert proto.rank_of(["x"], ["a", "b"]) == 0


def test_abstention_signals_known_vector():
    sig = proto.abstention_signals([1.0] + [0.0] * 9)
    assert sig["s1"] == 1.0
    assert sig["z1"] == pytest.approx(3.0)  # mean 0.1, population std 0.3
    assert sig["margin"] == pytest.approx(1.0)  # s1 - s10


def test_auc_perfect_inverse_ties_and_empty():
    assert proto.auc([3, 4], [1, 2]) == 1.0
    assert proto.auc([1, 2], [3, 4]) == 0.0
    assert proto.auc([1, 2], [1, 2]) == 0.5  # (tie + loss + win + tie) / 4
    assert proto.auc([1], [1]) == 0.5
    assert proto.auc([], [1]) is None


def test_best_threshold_keeps_found_positives():
    values = [0.9, 0.7, 0.5, 0.6, 0.2]
    is_pos = [True, True, True, False, False]
    found = [True, True, False, False, False]
    r = proto.best_threshold(values, is_pos, found)
    assert r["threshold"] == 0.7 and r["lost"] == 0
    assert r["excluded"] == 2 and r["negatives"] == 2


def test_intent_leave_one_out_sign():
    q = [[1.0, 0.0], [0.9, 0.1], [0.0, 1.0], [0.1, 0.9]]
    scores = proto.intent_scores(q, [True, True, False, False])
    assert scores[0] > 0 and scores[1] > 0 and scores[2] < 0 and scores[3] < 0


def _dump(split="dev"):
    return {
        "split": split,
        "catalog": [{"id": str(i), "name": n, "kind": "skill", "desc": n} for i, n in enumerate(["a", "b", "c"])],
        "rows": [
            {"prompt": "p1", "expect": ["a"], "hits": ["b", "a"], "fts": [{"name": "b", "score": -2}, {"name": "a", "score": -1}], "nterms": 2},
            {"prompt": "p2", "expect": [], "hits": [], "fts": [], "nterms": 0},
        ],
    }


def test_load_dump_rejects_non_dev_split(tmp_path):
    f = tmp_path / "d.json"
    f.write_text(json.dumps(_dump("holdout")), encoding="utf8")
    with pytest.raises(proto.SplitError):
        proto.load_dump(f)
    assert proto.main([str(f)]) == 2
    f.write_text(json.dumps(_dump("dev")), encoding="utf8")
    assert proto.load_dump(f)["split"] == "dev"


def test_analyze_end_to_end_with_synthetic_embeddings():
    cat = [[1.0, 0.0], [0.0, 1.0], [0.7071, 0.7071]]
    q = [[1.0, 0.0], [0.0, 1.0]]
    res = proto.analyze(_dump(), cat, q)
    base = res["variants"]["base/matched"]
    assert base["named"] == 1 and base["noise"] == 1 and base["negNamed"] == 0
    assert res["variants"]["e5/top3"]["r1"] == 1
    assert res["variants"]["e5/matched"]["noise"] == 1  # row 1 gets 2 names, one unexpected; row 2 gets 0
    assert res["rows"][0]["ranks"]["rrf-k40"] == 1
    assert set(res["signals"]) == set(proto.SIGNALS)
    assert "dev only" in proto.format_report(res, 2)


def test_cache_key_depends_on_names_and_descriptions():
    c1 = [{"name": "a", "desc": "x"}]
    assert proto.cache_key("m", c1) == proto.cache_key("m", [{"name": "a", "desc": "x"}])
    assert proto.cache_key("m", c1) != proto.cache_key("m", [{"name": "a", "desc": "y"}])
    assert proto.cache_key("m", c1) != proto.cache_key("n", c1)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_dump_cjs_refuses_non_dev_split_before_opening_index(tmp_path):
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps({"cases": [{"prompt": "x", "expect": [], "split": "holdout"}]}), encoding="utf8")
    out = tmp_path / "out.json"
    r = subprocess.run(["node", str(ROOT / "scripts" / "e5_rrf_dump.cjs"), str(ROOT), str(cases), "holdout", str(out)],
                       capture_output=True, text=True)
    assert r.returncode == 2
    assert not out.exists()
