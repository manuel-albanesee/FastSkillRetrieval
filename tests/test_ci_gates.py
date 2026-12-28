"""Behaviour of the CI workflow and of the three deterministic gates it runs."""

import importlib.util
import json
import shlex
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def step_commands(job):
    return [step.get("run", "") for step in job["steps"]]


def test_workflow_matrix_and_runtime_probe():
    jobs = workflow()["jobs"]
    job = jobs["test"]
    matrix = job["strategy"]["matrix"]
    assert matrix["os"] == ["ubuntu-latest", "windows-latest"]
    assert matrix["node"] == ["22.16.0", "24"]
    assert job["strategy"]["fail-fast"] is False
    assert all(item["timeout-minutes"] > 0 for item in jobs.values())

    runs = step_commands(job)
    probe = next(index for index, run in enumerate(runs) if "fts5" in run)
    tests = next(index for index, run in enumerate(runs) if "pytest" in run)
    assert probe < tests
    assert any("--python 3.13" in run for run in runs)

    node = shutil.which("node")
    assert node, "node is required"
    _, flag, source = shlex.split(runs[probe])
    assert subprocess.run([node, flag, source], capture_output=True).returncode == 0
    broken = source.replace("USING fts5", "USING missing_module")
    assert broken != source
    assert subprocess.run([node, flag, broken], capture_output=True).returncode != 0


def test_report_rejects_unexpected_skip_and_empty_run(tmp_path):
    gate = script("check_test_report")

    def report(*cases):
        path = tmp_path / "report.xml"
        body = "".join(
            f'<testcase classname="tests.t" name="{name}">{child}</testcase>'
            for name, child in cases
        )
        path.write_text(f"<testsuites><testsuite>{body}</testsuite></testsuites>", "utf-8")
        return str(path)

    passed, skipped = ("test_ok", ""), ("test_max_path", "<skipped/>")
    assert gate.main([report(passed)]) == 0
    assert gate.main([report()]) == 1
    assert gate.main([report(("test_bad", "<failure/>"))]) == 1
    assert gate.main([report(passed, ("test_boom", "<error/>"))]) == 1
    assert gate.main([report(passed, skipped)]) == 1
    assert gate.main([report(passed, skipped), "--allow-skip", "max_path"]) == 0
    assert gate.main([report(skipped), "--allow-skip", "max_path"]) == 1
    assert gate.main([report(passed, skipped), "--allow-skip", "max_path",
                      "--require", "max_path"]) == 1
    assert gate.main([report(passed), "--require", "max_path"]) == 1
    assert gate.main([report(("test_max_path", "")), "--require", "max_path"]) == 0
    assert gate.main([str(tmp_path / "absent.xml")]) == 1


def test_ruff_gate_blocks_only_new_findings(tmp_path):
    gate = script("ruff_gate")
    source = tmp_path / "src" / "a.py"
    source.parent.mkdir()

    def findings(*rows):
        return [
            {"code": "E501", "filename": str(source), "location": {"row": row}} for row in rows
        ]

    source.write_text("x = 1\n", "utf-8")
    baseline = gate.fingerprints(findings(1), tmp_path)
    assert [key[1] for key in baseline] == ["src/a.py"]

    source.write_text("\n\n    x = 1\n", "utf-8")
    assert not gate.new_findings(gate.fingerprints(findings(3), tmp_path), baseline)

    source.write_text("x = 1\nx = 1\ny = 2\n", "utf-8")
    added = gate.new_findings(gate.fingerprints(findings(1, 2, 3), tmp_path), baseline)
    assert sorted(added.values()) == [1, 1]

    stored = tmp_path / "baseline.json"
    gate.save_baseline(stored, baseline)
    assert gate.load_baseline(stored) == baseline

    def run(report, code):
        return lambda root: subprocess.CompletedProcess([], code, report, "boom")

    args = ["--root", str(tmp_path), "--baseline", str(stored)]
    old, new = json.dumps(findings(1)), json.dumps(findings(1, 3))
    assert gate.main(args, run(old, 1)) == 0
    assert gate.main(args, run(new, 1)) == 1
    assert gate.main(args, run("", 2)) == 2
    assert gate.main(args, run("not json", 1)) == 2
    assert gate.main([*args, "--update"], run(new, 1)) == 0
    assert gate.main(args, run(new, 1)) == 0


def test_package_check_reports_missing_asset(tmp_path, capsys):
    check = script("verify_package")
    assets = tmp_path / "src" / "fastskillretrieval" / "assets"
    (assets / "mod").mkdir(parents=True)
    for name in ("a.cjs", "mod/b.json", "mod/x.test.ts", "mod/config.json", "mod/listing.jsonl"):
        (assets / name).write_text("", "utf-8")
    dist = tmp_path / "dist"
    dist.mkdir()

    def build(wheel_names, sdist_names):
        with zipfile.ZipFile(dist / "p-1-py3-none-any.whl", "w") as archive:
            for name in wheel_names:
                archive.writestr(f"fastskillretrieval/assets/{name}", "")
        with tarfile.open(dist / "p-1.tar.gz", "w:gz") as archive:
            for name in sdist_names:
                archive.add(assets / name, f"p-1/src/fastskillretrieval/assets/{name}")

    full = ["a.cjs", "mod/b.json"]
    args = [str(dist), "--root", str(tmp_path)]
    build(full, full)
    assert check.main(args) == 0
    capsys.readouterr()
    build(["a.cjs"], full)
    assert check.main(args) == 1
    assert "wheel: missing mod/b.json" in capsys.readouterr().out
    build(full, ["mod/b.json"])
    assert check.main(args) == 1
    assert "sdist: missing a.cjs" in capsys.readouterr().out


def test_workflow_is_read_only():
    data = workflow()
    # PyYAML reads the bare `on` key as the boolean True.
    assert set(data[True]) == {"push", "pull_request"}
    # A branch with an open pull request runs once, not once per event.
    assert data[True]["push"] == {"branches": ["main"]}
    assert data["permissions"] == {"contents": "read"}
    assert data["concurrency"]["group"]
    for job in data["jobs"].values():
        assert "permissions" not in job
        for step in job["steps"]:
            if step.get("uses", "").startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] is False
            run = step.get("run", "")
            for command in ("git push", "git commit", "twine", "uv publish", "gh release"):
                assert command not in run
            assert "secrets." not in json.dumps(step)
