"""The release verifier recomputes everything and never rewards a broken run."""

import copy
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).parents[1]
SCRIPTS = ROOT / "scripts"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


cases_mod = load("release_cases")
gate = load("release_gate")
HEX = "a" * 64


def case(ident, lang="en", groups=(("x",),), split="dev", **extra):
    groups = [list(g) for g in groups]
    request = ("negative", "single", "compound")[min(len(groups), 2)]
    return {"id": ident, "family": f"f-{ident}", "lang": lang, "origin": "synthetic",
            "split": split, "prompt": f"prompt {ident}", "request": request, "groups": groups,
            "allow_shared": False, "exclusions": [], "segment": "unclassified",
            "rationale": "r", "criterion": "c", **extra}


def doc(cases, split="dev", consulted=False):
    meta = {"id": "s", "split": split, "consulted": consulted, "client": "claude", "catalog": "c"}
    return {"version": 2, "kind": "cases", "set": meta, "cases": cases}


def item(ident, body="none", kind="skill", described=False):
    return {"id": ident, "kind": kind, "body": body, "described": described}


def row(ident, visible=(), ms=50, status="ok", pool=None):
    visible = [item(v) if isinstance(v, str) else v for v in visible]
    return {"id": ident, "status": status, "error": None if status == "ok" else status,
            "visible": visible,
            "suppression": {"suppressed": False, "decision": "pass", "reason": None},
            "candidates": [{"id": v["id"], "kind": v["kind"]} for v in visible],
            "route": "lexical", "pool": pool, "contextBytes": 100 if visible else 0,
            "ms": ms, "stderr": False}


def report(document, rows, arm="base"):
    prints = {key: HEX for key in ("registry", "sources", "selector", "config", "dependencies")}
    prints["cases"] = gate.cases_digest(json.dumps(document).encode())
    prints["evaluator"] = gate.evaluator_digest()
    return {"version": 2, "kind": "report",
            "meta": {"arm": arm, "platform": "linux", "node": "v24", "head": "0" * 40,
                     "fingerprints": prints},
            "rows_sha256": gate.rows_digest(rows),
            "summary": gate.summarize(document["cases"], rows), "rows": rows}


def run(document, rep, final=False, baseline=None):
    return gate.evaluate(document, json.dumps(document).encode(), rep, final, baseline)


def simple():
    document = doc([case("a"), case("b", groups=()), case("c", groups=(("x",), ("y",)))])
    rows = [row("a", ["x", "z"]), row("b"), row("c", ["x", "y"])]
    return document, rows


def test_valid_run_is_descriptive_without_final():
    document, rows = simple()
    result = run(document, report(document, rows))
    assert result["outcome"] == "descriptive"
    en = result["metrics"]["en"]
    assert (en["top1"]["hits"], en["top1"]["n"], en["top1"]["rate"]) == (1, 1, 1.0)
    assert en["top3"]["hits"] == 1 and en["complete"]["hits"] == 1
    assert en["false_positive_rate"]["hits"] == 0 and en["false_positive_rate"]["n"] == 1
    assert en["off_label_mean"] == pytest.approx(1 / 3)
    assert result["latency_ms"] == {"p50": 50, "p95": 50, "p99": 50}
    assert en["coverage20"] is None


def test_summary_counts():
    document, rows = simple()
    assert gate.summarize(document["cases"], rows) == {"en": {
        "cases": 3, "single": 1, "compound": 1, "negative": 1, "errors": 0,
        "top1": 1, "top3": 1, "complete": 1, "false_positives": 0}}


def test_position_matters():
    document = doc([case("a"), case("b"), case("c")])
    rows = [row("a", ["q", "x"]), row("b", ["q", "r", "x"]), row("c", ["q", "r", "s", "x"])]
    en = run(document, report(document, rows))["metrics"]["en"]
    assert (en["top1"]["hits"], en["top3"]["hits"]) == (0, 2)


@pytest.mark.parametrize("mutate,needle", [
    (lambda r: r["summary"]["en"].update(top1=0), "summary"),
    (lambda r: r["rows"][0]["visible"].reverse(), "rows digest"),
    (lambda r: r["rows"][0].update(ms=1), "rows digest"),
    (lambda r: r["meta"]["fingerprints"].update(cases="b" * 64), "cases fingerprint"),
    (lambda r: r["meta"]["fingerprints"].update(evaluator="b" * 64), "evaluator"),
    (lambda r: r["meta"]["fingerprints"].update(selector="short"), "selector"),
    (lambda r: r["meta"]["fingerprints"].pop("registry"), "registry"),
    (lambda r: r.update(version=1), "version"),
    (lambda r: r.update(kind="cases"), "version"),
    (lambda r: r.pop("meta"), "malformed"),
    (lambda r: r["rows"][0].pop("ms"), "row a"),
    (lambda r: r.update(rows=None), "malformed"),
])
def test_altered_report_is_invalid(mutate, needle):
    document, rows = simple()
    altered = copy.deepcopy(report(document, rows))
    mutate(altered)
    result = run(document, altered)
    assert result["outcome"] == "invalid"
    assert needle in " ".join(result["reasons"])


def rebuilt(mutate):
    """A row altered before the digest and summary are computed: only consistency can tell."""
    document, rows = simple()
    mutate(rows[0])
    return run(document, report(document, rows))


@pytest.mark.parametrize("mutate", [
    lambda r: r["visible"].append(item("x")),
    lambda r: r["candidates"].pop(),
    lambda r: r["suppression"].update(suppressed=True),
    lambda r: r.update(contextBytes=0),
    lambda r: r.update(error="boom"),
    lambda r: r.update(ms=1.5),
    lambda r: r.update(ms=-1),
    lambda r: r.update(ms=True),
    lambda r: r.update(contextBytes=1.5),
    lambda r: r["visible"][0].update(body="whole"),
    lambda r: r["visible"][0].update(described=True),
    lambda r: r.update(extra=1),
])
def test_inconsistent_row_is_invalid(mutate):
    result = rebuilt(mutate)
    assert result["outcome"] == "invalid"
    assert result["reasons"] == ["row a is inconsistent"]


@pytest.mark.parametrize("kind", ["missing", "duplicate", "unknown"])
def test_missing_duplicate_or_unknown_row(kind):
    document, rows = simple()
    if kind == "missing":
        rows = rows[:-1]
    elif kind == "duplicate":
        rows = rows + [rows[0]]
    else:
        rows = rows + [row("zz")]
    rep = report(document, rows[:3] if kind == "unknown" else rows)
    rep["rows"], rep["rows_sha256"] = rows, gate.rows_digest(rows)
    result = run(document, rep)
    assert result["outcome"] == "invalid"
    assert "row ids" in " ".join(result["reasons"])


@pytest.mark.parametrize("status", ["timeout", "error"])
def test_failed_negative_is_never_an_abstention(status):
    document, rows = simple()
    rows[1] = row("b", status=status)
    result = run(document, report(document, rows))
    assert result["outcome"] == "invalid" and "metrics" not in result
    assert f"row b: {status}" in result["reasons"]
    assert gate.summarize(document["cases"], rows)["en"]["errors"] == 1


def test_one_resource_cannot_cover_two_groups():
    groups = (("x", "y"), ("x",))
    document = doc([case("a", groups=groups), case("b", groups=groups),
                    case("c", groups=groups, allow_shared=True),
                    case("d", groups=(("x",), ("y",)))])
    rows = [row("a", ["x"]), row("b", ["x", "y"]), row("c", ["x"]), row("d", ["x"])]
    en = run(document, report(document, rows))["metrics"]["en"]
    assert (en["complete"]["hits"], en["complete"]["n"]) == (2, 4)


def test_matching_reassigns_and_alternatives():
    assert gate.covered([["x", "y"], ["x"]], {"x", "y"}, False)
    assert gate.covered([["x", "y"], ["y", "z"], ["x"]], {"x", "y", "z"}, False)
    assert not gate.covered([["x", "y"], ["y"], ["x"]], {"x", "y"}, False)
    assert gate.covered([["x", "w"], ["y"]], {"w", "y"}, False)
    assert not gate.covered([["x"], ["y"]], {"x"}, True)


def test_cut_name_described_agent_and_partial_body():
    document = doc([case("a"), case("b"), case("c")])
    cut = row("a")
    cut.update(candidates=[{"id": "x", "kind": "skill"}], contextBytes=1000)
    described = row("b", [item("x", kind="agent", described=True)])
    partial = row("c", [item("x"), item("q", "partial"), item("r", "full"), item("s", "absent")])
    en = run(document, report(document, [cut, described, partial]))["metrics"]["en"]
    assert en["top1"]["hits"] == 2
    assert en["agents_described_only"] == 1
    assert en["bodies"] == {"full": 1, "partial": 1, "absent": 1}
    assert en["superfluous_bodies"] == 2


def test_exclusions_missing_catalog_and_coverage():
    document = doc([case("a", exclusions=["bad"]), case("b", missing=[["gone"]]),
                    case("c", groups=(("x",), ("y",))), case("d", groups=())])
    rows = [row("a", ["x", "bad"], pool=["q", "x"]), row("b", pool=["q"]),
            row("c", pool=["x"] + [f"n{i}" for i in range(19)] + ["y"]), row("d", pool=[])]
    en = run(document, report(document, rows))["metrics"]["en"]
    assert en["excluded_hits"] == 1 and en["missing_catalog"] == 1
    assert (en["coverage20"]["hits"], en["coverage20"]["n"]) == (1, 3)


def test_rows_digest_is_the_canonical_form_shared_with_the_evaluator():
    # The same bytes release_eval.cjs hashes: sorted keys, no spaces, UTF-8 left unescaped.
    text = '[{"a":"\u00e9","b":1}]'
    assert gate.rows_digest([{"b": 1, "a": "\u00e9"}]) == hashlib.sha256(text.encode()).hexdigest()


def test_percentiles():
    values = list(range(1, 101))
    assert [gate.percentile(values, q) for q in (0.5, 0.95, 0.99)] == [50, 95, 99]
    assert gate.percentile([7, 3], 0.5) == 3 and gate.percentile([7], 0.0) == 7


def test_wilson_known_values():
    low, high = gate.wilson(17, 23)
    assert (low, high) == (pytest.approx(0.5353, abs=5e-4), pytest.approx(0.8745, abs=5e-4))
    assert gate.wilson(0, 10) == (0.0, pytest.approx(0.2775, abs=5e-4))
    assert gate.wilson(10, 10) == (pytest.approx(0.7225, abs=5e-4), pytest.approx(1.0))
    assert gate.wilson(0, 0) is None


def final_run(single=200, compound=100, negative=200, miss=None, ms=50, langs=("en", "it")):
    """Blind set of the given size per language; `miss[metric]` cases fail that metric."""
    miss = miss or {}
    cases, rows = [], []
    for lang in langs:
        for i in range(single):
            ident = f"{lang}s{i}"
            cases.append(case(ident, lang, split="blind"))
            shown = ["x"]
            if i < miss.get("top1", 0):
                shown = ["q", "x"]
            if i < miss.get("top3", 0):
                shown = ["q"]
            rows.append(row(ident, shown, ms))
        for i in range(compound):
            ident = f"{lang}c{i}"
            cases.append(case(ident, lang, (("x",), ("y",)), split="blind"))
            rows.append(row(ident, ["x"] if i < miss.get("complete", 0) else ["x", "y"], ms))
        for i in range(negative):
            ident = f"{lang}n{i}"
            cases.append(case(ident, lang, (), split="blind"))
            rows.append(row(ident, ["q"] if i < miss.get("fp", 0) else [], ms))
    document = doc(cases, split="blind")
    return run(document, report(document, rows), final=True)


def test_final_passes_exactly_at_the_thresholds():
    result = final_run(miss={"top1": 50, "top3": 20, "complete": 20, "fp": 10}, ms=150)
    assert result["outcome"] == "passed" and not result["failures"] and not result["gaps"]
    assert "en top1" in result["uncertain"] and "it false_positive_rate" in result["uncertain"]


def test_clear_pass_is_not_uncertain():
    assert final_run()["uncertain"] == []


@pytest.mark.parametrize("miss,name", [
    ({"top1": 51}, "top1"), ({"top3": 21}, "top3"),
    ({"complete": 21}, "complete"), ({"fp": 11}, "false_positive_rate"),
])
def test_final_fails_one_past_the_threshold(miss, name):
    result = final_run(miss=miss)
    assert result["outcome"] == "failed"
    assert result["failures"] == [f"en {name}", f"it {name}"]


def test_slow_platform_fails():
    result = final_run(ms=151)
    assert result["outcome"] == "failed" and result["failures"] == ["latency p95"]


@pytest.mark.parametrize("sizes,name", [
    ({"single": 199}, "top1"), ({"compound": 99}, "complete"),
    ({"negative": 199}, "false_positive_rate"),
])
def test_small_sample_is_indeterminate(sizes, name):
    result = final_run(**sizes)
    assert result["outcome"] == "indeterminate"
    assert f"en {name}" in result["gaps"] and f"it {name}" in result["gaps"]


def test_missing_language_is_indeterminate():
    result = final_run(langs=("en",))
    assert result["outcome"] == "indeterminate" and "it: no cases" in result["gaps"]


def test_measured_failure_outranks_a_gap():
    assert final_run(miss={"top1": 51}, langs=("en",))["outcome"] == "failed"


@pytest.mark.parametrize("split,consulted,needle", [
    ("dev", False, "blind"), ("blind", True, "consulted"),
])
def test_final_needs_an_unconsulted_blind_set(split, consulted, needle):
    document = doc([case("a", split=split)], split=split, consulted=consulted)
    result = run(document, report(document, [row("a", ["x"])]), final=True)
    assert result["outcome"] == "invalid" and needle in " ".join(result["reasons"])


def test_compare_is_paired_clustered_and_deterministic():
    cases = [case(f"a{i}", family=f"fam{i // 2}") for i in range(20)]
    cases.append(case("n", groups=()))
    document = doc(cases)
    old = [row(c["id"], ["x"] if i < 6 else ["q"]) for i, c in enumerate(cases[:-1])]
    new = [row(c["id"], ["x"] if i < 12 else ["q"]) for i, c in enumerate(cases[:-1])]
    old.append(row("n", ["q"]))
    new.append(row("n"))
    base, rep = report(document, old, "old"), report(document, new)
    first = run(document, rep, baseline=base)
    assert first == run(document, rep, baseline=base)
    delta = first["compare"]["en"]["top1"]
    assert delta["delta"] == pytest.approx(0.3) and delta["n"] == 20
    assert 0 <= delta["ci"][0] < 0.3 < delta["ci"][1] <= 0.6
    fp = first["compare"]["en"]["false_positive_rate"]
    assert fp["delta"] == -1.0 and fp["ci"] == [-1.0, -1.0]
    assert "complete" not in first["compare"]["en"]


def test_bootstrap_resamples_families_not_rows():
    # One family carries every gain: resampling families must often draw none of it.
    assert gate.bootstrap([(10, 10), (0, 10)]) == [0.0, 1.0]
    assert gate.bootstrap([(1, 2)]) == [0.5, 0.5]
    assert gate.RESAMPLES == 2000


def test_invalid_baseline_invalidates_the_comparison():
    document, rows = simple()
    base = report(document, rows[:-1])
    result = run(document, report(document, rows), baseline=base)
    assert result["outcome"] == "invalid"
    assert all(reason.startswith("baseline: ") for reason in result["reasons"])


@pytest.mark.parametrize("documents,needle", [
    ([doc([case("a", family="f"), case("b", family="f", split="pilot")])], "split"),
    ([doc([case("a", family="f")]),
      doc([case("b", family="f", split="pilot")], split="pilot")], "partitions"),
    ([doc([case("a"), case("b", prompt="  PROMPT   a ")])], "duplicate prompt"),
    ([doc([case("a")]), doc([case("a", prompt="other")])], "duplicate id"),
    ([doc([case("a", request="compound")])], "groups"),
    ([doc([case("a", groups=(), request="single")])], "groups"),
    ([doc([case("a", groups=(("x",), ("y",)), request="single")])], "groups"),
    ([doc([case("a", groups=([],))])], "groups"),
    ([doc([case("a", exclusions=["x"])])], "excluded"),
    ([doc([case("a", split="blind")], split="blind", consulted=True)], "consulted"),
    ([doc([case("a", lang="fr")])], "lang"),
    ([{"version": 1, "kind": "cases", "set": {}, "cases": []}], "version 2"),
])
def test_case_sets_are_rejected_before_the_run(documents, needle):
    assert needle in " ".join(cases_mod.validate(documents))


def test_bad_case_set_invalidates_the_report():
    document = doc([case("a"), case("b", prompt="prompt a")])
    result = run(document, report(document, [row("a", ["x"]), row("b", ["x"])]))
    assert result["outcome"] == "invalid" and "duplicate prompt" in " ".join(result["reasons"])


def test_converted_development_set_matches_the_history(tmp_path):
    out = tmp_path / "dev.json"
    assert cases_mod.main(["convert", "--out", str(out)]) == 0
    committed = ROOT / "evaluations" / "release-v2" / "dev.json"
    assert out.read_bytes() == committed.read_bytes().replace(b"\r\n", b"\n")
    document = json.loads(out.read_text(encoding="utf-8"))
    assert cases_mod.validate([document]) == [] and len(document["cases"]) == 151
    counts = {}
    for c in document["cases"]:
        key = (c["lang"], c["request"])
        counts[key] = counts.get(key, 0) + 1
    assert counts == {("en", "single"): 23, ("en", "compound"): 20, ("en", "negative"): 22,
                      ("it", "single"): 37, ("it", "compound"): 21, ("it", "negative"): 28}
    first = document["cases"][0]
    assert first["id"] == "retrieval-combinations/02_confirm/cases:1"
    assert first["family"] == "legacy:" + first["id"] and first["segment"] == "unclassified"
    assert document["cases"][1]["segment"] == "typed"
    assert cases_mod.main(["validate", str(out)]) == 0
    assert cases_mod.main(["validate", str(out), str(out)]) == 1


def test_segment_needs_exactly_one_explicit_type():
    assert cases_mod.segment("ask the subagent") == "typed"
    assert cases_mod.segment("usa il comando") == "typed"
    assert cases_mod.segment("ask the agent to load a skill") == "unclassified"
    assert cases_mod.segment("fix the build") == "unclassified"


def test_schema_accepts_cases_and_report():
    schema = json.loads((ROOT / "schemas" / "release-eval-v2.schema.json").read_text("utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    document, rows = simple()
    validator.validate(document)
    validator.validate(report(document, rows))
    committed = ROOT / "evaluations" / "release-v2" / "dev.json"
    validator.validate(json.loads(committed.read_text("utf-8")))
    assert not validator.is_valid(doc([case("a", request="negative")]))


@pytest.mark.parametrize("final,miss,code", [
    (False, False, 0), (True, False, 3), (False, True, 2),
])
def test_command_line_exit_codes(tmp_path, capsys, final, miss, code):
    document = doc([case("a", split="blind")], split="blind")
    rows = [row("a", ["x"], status="timeout" if miss else "ok")]
    cases_file, report_file = tmp_path / "c.json", tmp_path / "r.json"
    cases_file.write_text(json.dumps(document), encoding="utf-8")
    report_file.write_text(json.dumps(report(document, rows)), encoding="utf-8")
    argv = ["--cases", str(cases_file), "--report", str(report_file)]
    argv += ["--final"] if final else []
    assert gate.main(argv + ["--json"]) == code
    printed = json.loads(capsys.readouterr().out)
    assert gate.EXIT[printed["outcome"]] == code
    assert gate.main(argv + ["--compare", str(report_file)]) == code
    assert printed["outcome"] in capsys.readouterr().out


def test_failed_exit_code_and_unreadable_input(tmp_path, capsys):
    assert gate.EXIT == {"descriptive": 0, "passed": 0, "failed": 1, "invalid": 2,
                         "indeterminate": 3}
    missing = str(tmp_path / "none.json")
    assert gate.main(["--cases", missing, "--report", missing]) == 2
    assert "invalid" in capsys.readouterr().out


def test_coverage_needs_a_pool_on_every_positive():
    document = doc([case("a"), case("b")])
    rows = [row("a", ["x"], pool=["x"]), row("b", ["x"])]
    assert run(document, report(document, rows))["metrics"]["en"]["coverage20"] is None


def test_an_interval_that_only_touches_the_threshold_does_not_cross_it():
    def metrics(low_side):
        values = {}
        for name, (_, threshold, minimum, _) in gate.METRICS.items():
            ci = (threshold, 1.0) if low_side else (0.0, threshold)
            values[name] = {"n": minimum, "rate": threshold, "ci": ci}
        return {"en": values, "it": values}

    for low_side in (True, False):
        verdict = gate.judge(metrics(low_side), 150)
        assert verdict["uncertain"] == [] and verdict["outcome"] == "passed"


def test_evaluate_is_not_final_unless_asked():
    document, rows = simple()
    raw = json.dumps(document).encode()
    assert gate.evaluate(document, raw, report(document, rows))["outcome"] == "descriptive"


@pytest.mark.parametrize("argv", [["--report", "r"], ["--cases", "c"]])
def test_cases_and_report_are_both_required(argv):
    with pytest.raises(SystemExit) as stop:
        gate.main(argv)
    assert stop.value.code == 2
