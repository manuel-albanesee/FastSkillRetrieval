"""Fail on Ruff findings that are not already recorded in the baseline.

A finding is identified by rule, file and the hash of its stripped source line, with a count,
so moving lines around does not turn old findings into new ones.
Exit codes: 0 no new findings, 1 new findings, 2 Ruff or baseline error.
"""

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("scripts/ruff-baseline.json")
TARGETS = ("src", "tests", "scripts")


class ToolError(Exception):
    pass


def fingerprints(findings: list[dict], root: Path) -> Counter:
    """Count findings by (rule, relative POSIX path, sha256 of the stripped line)."""
    result: Counter = Counter()
    lines: dict[Path, list[str]] = {}
    for finding in findings:
        path = Path(finding["filename"])
        code = finding["code"] or "syntax-error"
        if code == "E902":
            raise ToolError(f"Ruff could not read {path}")
        if path not in lines:
            lines[path] = path.read_bytes().decode("utf-8", "replace").split("\n")
        row = finding["location"]["row"]
        line = lines[path][row - 1] if 0 < row <= len(lines[path]) else ""
        digest = hashlib.sha256(line.strip().encode()).hexdigest()
        result[(code, path.resolve().relative_to(root.resolve()).as_posix(), digest)] += 1
    return result


def new_findings(current: Counter, baseline: Counter) -> Counter:
    return current - baseline


def load_baseline(path: Path) -> Counter:
    data = json.loads(path.read_text(encoding="utf-8"))
    return Counter(
        {(item["rule"], item["file"], item["line_sha256"]): item["count"]
         for item in data["findings"]}
    )


def save_baseline(path: Path, counts: Counter) -> None:
    findings = [
        {"rule": rule, "file": file, "line_sha256": digest, "count": count}
        for (rule, file, digest), count in sorted(counts.items(), key=lambda kv: kv[0])
    ]
    text = json.dumps({"version": 1, "findings": findings}, indent=1) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def run_ruff(root: Path) -> subprocess.CompletedProcess:
    command = [sys.executable, "-m", "ruff", "check", "--no-cache", "--output-format", "json"]
    return subprocess.run(
        [*command, *TARGETS], cwd=root, capture_output=True, text=True, encoding="utf-8"
    )


def parse(process: subprocess.CompletedProcess) -> list[dict]:
    if process.returncode not in (0, 1):
        raise ToolError(f"Ruff exited with {process.returncode}: {process.stderr.strip()}")
    try:
        findings = json.loads(process.stdout)
    except json.JSONDecodeError as error:
        raise ToolError(f"Ruff produced no JSON report: {process.stderr.strip()}") from error
    return findings


def main(argv: list[str] | None = None, run=run_ruff) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--update", action="store_true", help="Rewrite the baseline")
    args = parser.parse_args(argv)
    baseline_path = args.baseline or args.root / BASELINE
    try:
        current = fingerprints(parse(run(args.root)), args.root)
        if args.update:
            save_baseline(baseline_path, current)
            print(f"Baseline updated: {current.total()} findings")
            return 0
        baseline = load_baseline(baseline_path)
    except (ToolError, OSError, ValueError, KeyError) as error:
        print(f"ruff gate error: {error}", file=sys.stderr)
        return 2
    added = new_findings(current, baseline)
    for (rule, file, _), count in sorted(added.items(), key=lambda kv: kv[0]):
        print(f"new: {rule} {file} (x{count})")
    print(f"ruff gate: {added.total()} new, {current.total()} total, {baseline.total()} baseline")
    return 1 if added else 0


if __name__ == "__main__":
    sys.exit(main())
