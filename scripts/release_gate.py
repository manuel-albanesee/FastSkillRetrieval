"""Verify a v2 release report: recompute everything from its rows and the case set.

Usage: release_gate.py --cases F --report R [--compare R0] [--final] [--json]
Outcomes and exit codes: passed/descriptive 0, failed 1, invalid 2, indeterminate 3.

The rows digest detects edits to a report. It cannot stop someone who regenerates the whole
report: the only guarantee against that is to run the evaluation again.
"""

import argparse
import hashlib
import json
import math
import random
import sys
from pathlib import Path

SCRIPTS = Path(__file__).parent
sys.path.insert(0, str(SCRIPTS))

import release_cases  # noqa: E402

EXIT = {"descriptive": 0, "passed": 0, "failed": 1, "invalid": 2, "indeterminate": 3}
# metric: (request type, threshold, final minimum per language, higher is better)
METRICS = {
    "top1": ("single", 0.75, 200, True),
    "top3": ("single", 0.90, 200, True),
    "complete": ("compound", 0.80, 100, True),
    "false_positive_rate": ("negative", 0.05, 200, False),
}
MAX_P95_MS = 150
Z = 1.959963984540054
RESAMPLES = 2000
SEED = 20261228
ROW_KEYS = {"id", "status", "error", "visible", "suppression", "candidates", "route", "pool",
            "contextBytes", "ms", "stderr"}
FINGERPRINTS = ("cases", "registry", "sources", "selector", "config", "evaluator", "dependencies")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def cases_digest(raw: bytes) -> str:
    return sha256(raw.replace(b"\r\n", b"\n"))


def evaluator_digest() -> str:
    parts = [f"{name}\0{cases_digest((SCRIPTS / name).read_bytes())}\n"
             for name in ("release_eval.cjs", "release_gate.py")]
    return sha256("".join(parts).encode())


def rows_digest(rows: list) -> str:
    text = json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(text.encode())


def covered(groups: list, shown: set, shared: bool) -> bool:
    """Whether every group has a visible resource, its own one unless sharing is allowed."""
    if shared:
        return all(shown.intersection(group) for group in groups)
    owner: dict = {}

    def assign(index: int, seen: set) -> bool:
        for resource in groups[index]:
            if resource in shown and resource not in seen:
                seen.add(resource)
                if resource not in owner or assign(owner[resource], seen):
                    owner[resource] = index
                    return True
        return False

    return all(assign(index, set()) for index in range(len(groups)))


def outcomes(case: dict, row: dict) -> dict:
    """The yes/no observations of one case. A row that is not ok never succeeds."""
    ok = row["status"] == "ok"
    ids = [item["id"] for item in row["visible"]] if ok else []
    groups = case["groups"]
    if case["request"] == "single":
        return {"top1": bool(set(ids[:1]) & set(groups[0])),
                "top3": bool(set(ids[:3]) & set(groups[0]))}
    if case["request"] == "compound":
        return {"complete": covered(groups, set(ids), case["allow_shared"])}
    return {"false_positive_rate": bool(ids)}


def summarize(cases: list, rows: list) -> dict:
    by_id = {row["id"]: row for row in rows}
    summary: dict = {}
    for case in cases:
        row = by_id.get(case["id"])
        if row is None:
            continue
        total = summary.setdefault(case["lang"], dict.fromkeys(
            ("cases", "single", "compound", "negative", "errors", "top1", "top3", "complete",
             "false_positives"), 0))
        total["cases"] += 1
        total[case["request"]] += 1
        total["errors"] += row["status"] != "ok"
        for name, hit in outcomes(case, row).items():
            total["false_positives" if name == "false_positive_rate" else name] += hit
    return summary


def wilson(hits: int, n: int) -> tuple | None:
    if not n:
        return None
    p = hits / n
    scale = 1 + Z * Z / n
    center = (p + Z * Z / (2 * n)) / scale
    half = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / scale
    return max(0.0, center - half), min(1.0, center + half)


def percentile(values: list, q: float):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]


def latency(rows: list) -> dict:
    values = [row["ms"] for row in rows]
    return {f"p{int(q * 100)}": percentile(values, q) for q in (0.5, 0.95, 0.99)}


def proportion(flags: list) -> dict:
    hits, n = sum(flags), len(flags)
    return {"hits": hits, "n": n, "rate": hits / n if n else None, "ci": wilson(hits, n)}


def visible_counts(pairs: list) -> dict:
    """What the visible resources of every row add up to."""
    bodies = {"full": 0, "partial": 0, "absent": 0}
    off_label = superfluous = described_only = excluded = 0
    for case, row in pairs:
        expected = {item for group in case["groups"] for item in group}
        for item in row["visible"]:
            off_label += item["id"] not in expected
            excluded += item["id"] in case["exclusions"]
            described_only += item["described"] and item["body"] == "none"
            if item["body"] in bodies:
                bodies[item["body"]] += 1
            superfluous += item["body"] in ("full", "partial") and item["id"] not in expected
    return {"off_label_mean": off_label / len(pairs), "superfluous_bodies": superfluous,
            "bodies": bodies, "agents_described_only": described_only, "excluded_hits": excluded}


def pool_coverage(pairs: list) -> dict | None:
    """How often the first 20 of the pool hold every group; None unless all positives have one."""
    coverage = [
        all(set(row["pool"][:20]).intersection(group) for group in case["groups"])
        for case, row in pairs
        if case["groups"] and row["pool"] is not None
    ]
    positives = sum(bool(case["groups"]) for case, _ in pairs)
    return proportion(coverage) if coverage and len(coverage) == positives else None


def language_metrics(pairs: list) -> dict:
    flags: dict = {name: [] for name in METRICS}
    for case, row in pairs:
        for name, hit in outcomes(case, row).items():
            flags[name].append(hit)
    result = {name: proportion(values) for name, values in flags.items()}
    result.update(
        visible_counts(pairs),
        missing_catalog=sum(bool(case.get("missing")) for case, _ in pairs),
        coverage20=pool_coverage(pairs),
        latency_ms=latency([row for _, row in pairs]),
    )
    return result


def bad_body(item: dict) -> bool:
    return (item["body"] not in ("full", "partial", "absent", "none")
            or (item["described"] and item["kind"] != "agent"))


def visible_consistent(row: dict) -> bool:
    """The visible resources are distinct candidates that really reached the context."""
    visible = row["visible"]
    ids = [item["id"] for item in visible]
    known = {candidate["id"] for candidate in row["candidates"]}
    if len(set(ids)) != len(ids) or not known.issuperset(ids):
        return False
    if visible and (row["suppression"]["suppressed"] or not row["contextBytes"]):
        return False
    return not any(map(bad_body, visible))


def consistent(row: dict) -> bool:
    """Internal coherence of one row, independent of the digests."""
    if set(row) != ROW_KEYS:
        return False
    if any(type(row[key]) is not int or row[key] < 0 for key in ("ms", "contextBytes")):
        return False
    if not visible_consistent(row):
        return False
    return row["status"] != "ok" or row["error"] is None


def fingerprint_problems(prints: dict, raw: bytes) -> list[str]:
    problems = []
    for name in FINGERPRINTS:
        value = prints.get(name)
        if not isinstance(value, str) or len(value) != 64:
            problems.append(f"missing or malformed {name} fingerprint")
    if prints.get("cases") != cases_digest(raw):
        problems.append("cases fingerprint differs from the case file")
    if prints.get("evaluator") != evaluator_digest():
        problems.append("evaluator fingerprint differs from this evaluator")
    return problems


def row_problems(rows: list) -> list[str]:
    problems = []
    for row in rows:
        if row.get("status") != "ok":
            problems.append(f"row {row['id']}: {row.get('status')}")
        if not consistent(row):
            problems.append(f"row {row['id']} is inconsistent")
    return problems


def report_problems(cases: list, raw: bytes, report: dict) -> list[str]:
    if report["version"] != 2 or report["kind"] != "report":
        return ["not a version 2 report"]
    problems = fingerprint_problems(report["meta"]["fingerprints"], raw)
    rows = report["rows"]
    if sorted(row["id"] for row in rows) != sorted(case["id"] for case in cases):
        problems.append("row ids differ from case ids (missing, duplicate or unknown)")
    problems += row_problems(rows)
    if report["rows_sha256"] != rows_digest(rows):
        problems.append("rows digest differs from the rows")
    if not problems and report["summary"] != summarize(cases, rows):
        problems.append("summary differs from the rows")
    return problems


def checked(cases: list, raw: bytes, report: dict) -> list[str]:
    try:
        return report_problems(cases, raw, report)
    except (KeyError, TypeError, AttributeError):
        return ["malformed report"]


def bootstrap(clusters: list) -> list:
    """95% interval of sum(gain)/sum(n), resampling whole families with a fixed seed."""
    rng = random.Random(SEED)
    size = len(clusters)
    deltas = []
    for _ in range(RESAMPLES):
        sample = [clusters[rng.randrange(size)] for _ in range(size)]
        deltas.append(sum(gain for gain, _ in sample) / sum(n for _, n in sample))
    return [percentile(deltas, 0.025), percentile(deltas, 0.975)]


def compare(cases: list, rows: list, baseline: list) -> dict:
    new = {row["id"]: row for row in rows}
    old = {row["id"]: row for row in baseline}
    clusters: dict = {}
    for case in cases:
        before = outcomes(case, old[case["id"]])
        for name, hit in outcomes(case, new[case["id"]]).items():
            families = clusters.setdefault(case["lang"], {}).setdefault(name, {})
            gain, n = families.get(case["family"], (0, 0))
            families[case["family"]] = (gain + hit - before[name], n + 1)
    result: dict = {}
    for lang, metrics in clusters.items():
        for name, families in metrics.items():
            values = [families[key] for key in sorted(families)]
            n = sum(count for _, count in values)
            result.setdefault(lang, {})[name] = {
                "delta": sum(gain for gain, _ in values) / n, "n": n, "ci": bootstrap(values)}
    return result


def judge_language(lang: str, metrics: dict, failures: list, gaps: list, uncertain: list) -> None:
    for name, (_, threshold, minimum, higher) in METRICS.items():
        value = metrics[name]
        label = f"{lang} {name}"
        if value["n"] < minimum:
            gaps.append(label)
            continue
        if value["rate"] < threshold if higher else value["rate"] > threshold:
            failures.append(label)
        low, high = value["ci"]
        if low < threshold < high:
            uncertain.append(label)


def judge(metrics: dict, p95: int) -> dict:
    """Thresholds of the final run, separately for each language."""
    failures, gaps, uncertain = [], [], []
    for lang in ("en", "it"):
        if lang not in metrics:
            gaps.append(f"{lang}: no cases")
            continue
        judge_language(lang, metrics[lang], failures, gaps, uncertain)
    if p95 > MAX_P95_MS:
        failures.append("latency p95")
    outcome = "failed" if failures else "indeterminate" if gaps else "passed"
    return {"outcome": outcome, "failures": failures, "gaps": gaps, "uncertain": uncertain}


def evaluate(document: dict, raw: bytes, report: dict, final: bool = False,
             baseline: dict | None = None) -> dict:
    reasons = release_cases.validate([document])
    if reasons:
        return {"outcome": "invalid", "reasons": reasons}
    cases = document["cases"]
    if final and document["set"]["split"] != "blind":
        reasons.append("a final run needs a blind set")
    reasons += checked(cases, raw, report)
    if baseline is not None:
        reasons += [f"baseline: {problem}" for problem in checked(cases, raw, baseline)]
    if reasons:
        return {"outcome": "invalid", "reasons": reasons}
    by_id = {row["id"]: row for row in report["rows"]}
    pairs: dict = {}
    for case in cases:
        pairs.setdefault(case["lang"], []).append((case, by_id[case["id"]]))
    result = {"outcome": "descriptive", "arm": report["meta"]["arm"],
              "metrics": {lang: language_metrics(items) for lang, items in pairs.items()},
              "latency_ms": latency(report["rows"])}
    if baseline is not None:
        result["compare"] = compare(cases, report["rows"], baseline["rows"])
    if final:
        result.update(judge(result["metrics"], result["latency_ms"]["p95"]))
    return result


def render(result: dict) -> str:
    lines = [f"outcome: {result['outcome']}"]
    for key in ("reasons", "failures", "gaps", "uncertain"):
        lines += [f"{key}: {item}" for item in result.get(key, [])]
    for lang, metrics in sorted(result.get("metrics", {}).items()):
        for name in METRICS:
            value = metrics[name]
            if value["n"]:
                low, high = value["ci"]
                lines.append(f"{lang} {name}: {value['hits']}/{value['n']} "
                             f"= {value['rate']:.3f} [{low:.3f}, {high:.3f}]")
        lines.append(f"{lang} off_label_mean: {metrics['off_label_mean']:.3f}, "
                     f"superfluous_bodies: {metrics['superfluous_bodies']}, "
                     f"latency_ms: {metrics['latency_ms']}")
    for lang, metrics in sorted(result.get("compare", {}).items()):
        for name, value in metrics.items():
            low, high = value["ci"]
            lines.append(f"{lang} delta {name}: {value['delta']:+.3f} [{low:+.3f}, {high:+.3f}]")
    if "latency_ms" in result:
        lines.append(f"latency_ms: {result['latency_ms']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--final", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        raw = args.cases.read_bytes()
        report = json.loads(args.report.read_bytes())
        baseline = json.loads(args.compare.read_bytes()) if args.compare else None
        result = evaluate(json.loads(raw), raw, report, args.final, baseline)
    except (OSError, ValueError) as error:
        result = {"outcome": "invalid", "reasons": [f"unreadable input: {type(error).__name__}"]}
    print(json.dumps(result, indent=1) if args.json else render(result))
    return EXIT[result["outcome"]]


if __name__ == "__main__":
    sys.exit(main())
