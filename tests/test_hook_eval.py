from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "src" / "fastskillretrieval" / "assets" / "fsr-hook.cjs"
EVAL = ROOT / "scripts" / "hook_eval.cjs"
PROMPT = "segreti rotazione"  # reachable only through EXPAND: 'segret*' -> secret secrets security


def _node_has_sqlite() -> bool:
    if shutil.which("node") is None:
        return False
    probe = subprocess.run(["node", "-e", "require('node:sqlite')"], capture_output=True)
    return probe.returncode == 0


pytestmark = pytest.mark.skipif(not _node_has_sqlite(), reason="node with node:sqlite is required")


def _index(home: Path) -> None:
    index = home / "index" / "claude"
    index.mkdir(parents=True)
    db = sqlite3.connect(index / "registry.sqlite3")
    db.executescript(
        "CREATE TABLE capabilities(id TEXT PRIMARY KEY,name TEXT,kind TEXT,status TEXT);"
        "CREATE VIRTUAL TABLE capability_fts USING fts5("
        "capability_id UNINDEXED,description,capabilities,use_when,aliases,technologies);")
    for i in range(300):
        db.execute("INSERT INTO capabilities VALUES(?,?,?,?)", (f"f{i}", f"filler{i}", "skill", "enabled"))
        db.execute("INSERT INTO capability_fts VALUES(?,?,?,?,?,?)", (f"f{i}", f"unrelated topic number{i}", "", "", "", ""))
    db.execute("INSERT INTO capabilities VALUES(?,?,?,?)", ("vault", "vault", "skill", "enabled"))
    db.execute("INSERT INTO capability_fts VALUES(?,?,?,?,?,?)",
               ("vault", "secret secrets security", "secret secrets security", "secret secrets security", "secret", "security"))
    db.commit()
    db.close()
    (index / "sources.json").write_text(json.dumps({"vault": {"kind": "skill", "name": "vault", "origin": "user"}}), encoding="utf-8")


def _cases(tmp_path: Path) -> Path:
    cases = [
        {"split": "dev", "prompt": PROMPT, "expect": ["vault"]},
        {"split": "holdout", "prompt": "zzzfoo barbaz", "expect": ["vault"]},
        {"split": "holdout", "prompt": "zzzfoo barbaz quux", "expect": []},
    ]
    path = tmp_path / "cases.json"
    path.write_text(json.dumps({"cases": cases}), encoding="utf-8")
    return path


def _eval(tmp_path: Path, *extra: str) -> str:
    proc = subprocess.run(["node", str(EVAL), str(_cases(tmp_path)), "--home", str(tmp_path), *extra],
                          capture_output=True, text=True, encoding="utf-8", check=True)
    return proc.stdout


def test_search_opts_expand_replaces_the_table(tmp_path: Path) -> None:
    _index(tmp_path)
    script = (
        "const {DatabaseSync}=require('node:sqlite');const hook=require(process.argv[1]);"
        "const db=new DatabaseSync(process.argv[2]+'/index/claude/registry.sqlite3',{readOnly:true});"
        "const names=h=>h.map(x=>x.name);"
        f"console.log(JSON.stringify({{plain:names(hook.search(db,{json.dumps(PROMPT)})),"
        f"same:names(hook.search(db,{json.dumps(PROMPT)},{{}})),"
        f"empty:names(hook.search(db,{json.dumps(PROMPT)},{{expand:new Map()}})),exported:hook.EXPAND instanceof Map}}));"
    )
    proc = subprocess.run(["node", "-e", script, str(HOOK), str(tmp_path)], capture_output=True, text=True, encoding="utf-8", check=True)
    out = json.loads(proc.stdout)
    assert out["plain"] == ["vault"]
    assert out["same"] == out["plain"]
    assert out["empty"] == []
    assert out["exported"] is True


def test_split_holdout_counts_only_holdout_cases(tmp_path: Path) -> None:
    _index(tmp_path)
    assert "cases 2 (positive 1, split holdout)" in _eval(tmp_path, "--split", "holdout")
    assert "cases 1 (positive 1, split dev)" in _eval(tmp_path, "--split", "dev")
    assert "cases 3 (positive 2, split all)" in _eval(tmp_path)


def test_rank_metrics_on_built_case(tmp_path: Path) -> None:
    _index(tmp_path)
    dev = _eval(tmp_path, "--split", "dev")
    assert "recall@1 1.00  recall@3 1.00  MRR 1.00" in dev
    both = _eval(tmp_path)
    assert "recall@1 0.50  recall@3 0.50  MRR 0.50" in both


def test_agent_hit_counts_as_named_but_never_as_a_body(tmp_path: Path) -> None:
    _index(tmp_path)
    # Real agent indexes stage all definitions as skills in SQLite.
    sources = tmp_path / "index" / "claude" / "sources.json"
    sources.write_text(
        json.dumps({"vault": {"name": "vault", "kind": "agent"}}),
        encoding="utf-8",
    )
    cases = tmp_path / "cases.json"
    data = {"cases": [{"prompt": "secret secrets security", "expect": ["vault"]}]}
    cases.write_text(json.dumps(data), encoding="utf-8")
    proc = subprocess.run(
        ["node", str(EVAL), str(cases), "--home", str(tmp_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    assert "named 1/1" in proc.stdout
    default = next(line for line in proc.stdout.splitlines() if "<- default" in line)
    assert default.split()[:5] == ["12", "0.30", "0", "0", "0"]


def test_ablate_prints_only_influential_keys(tmp_path: Path) -> None:
    _index(tmp_path)
    out = _eval(tmp_path, "--ablate")
    assert "dNamed  dBody  dWaste  dNeg  dNoise  dNegNamed  dMRR" in out
    assert re.search(r"^segret\*\s+-1\s", out, re.MULTILINE)
    assert not re.search(r"^sito\s", out, re.MULTILINE)
    assert not re.search(r"^dati\s", out, re.MULTILINE)
    assert "<- default" not in out


def test_negative_named_hit_counts_as_noise_and_ablation_shows_it(tmp_path: Path) -> None:
    _index(tmp_path)
    cases = tmp_path / "noise_cases.json"
    cases.write_text(json.dumps({"cases": [{"prompt": PROMPT, "expect": []}]}), encoding="utf-8")

    def run(*extra: str) -> str:
        return subprocess.run(["node", str(EVAL), str(cases), "--home", str(tmp_path), *extra],
                              capture_output=True, text=True, encoding="utf-8", check=True).stdout

    assert "noise 1  negatives-named 1" in run()
    out = run("--ablate")
    assert "noise 1 negatives-named 1" in out
    row = re.search(r"^segret\*\s+(.*)$", out, re.MULTILINE)
    assert row is not None
    cols = row.group(1).split()
    assert cols[4] == "-1" and cols[5] == "-1"  # dNoise, dNegNamed (after dNamed dBody dWaste dNeg)


def test_body_metric_requires_instructions_to_reach_the_rendered_context(tmp_path: Path) -> None:
    _index(tmp_path)
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps({"cases": [{"prompt": "secret secrets security", "expect": ["vault"]}]}))
    cmd = ["node", str(EVAL), str(cases), "--home", str(tmp_path)]

    def default_body_count() -> str:
        report = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
        return next(line.split()[2] for line in report.splitlines() if "<- default" in line)

    assert default_body_count() == "0"
    skill = tmp_path / "sources" / "claude" / "vault" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("# Vault instructions\n")
    assert default_body_count() == "1"
