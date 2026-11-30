from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "recall_at_k.cjs"


def _node_has_sqlite() -> bool:
    if shutil.which("node") is None:
        return False
    return subprocess.run(["node", "-e", "require('node:sqlite')"], capture_output=True).returncode == 0


pytestmark = pytest.mark.skipif(not _node_has_sqlite(), reason="node with node:sqlite is required")


def _index(home: Path) -> None:
    index = home / "index" / "claude"
    index.mkdir(parents=True)
    db = sqlite3.connect(index / "registry.sqlite3")
    db.executescript(
        "CREATE TABLE capabilities(id TEXT PRIMARY KEY,name TEXT,kind TEXT,status TEXT,manifest TEXT);"
        "CREATE VIRTUAL TABLE capability_fts USING fts5("
        "capability_id UNINDEXED,description,capabilities,use_when,aliases,technologies);")
    for i in range(30):
        db.execute("INSERT INTO capabilities VALUES(?,?,?,?,?)", (f"f{i}", f"filler{i}", "skill", "enabled", "{}"))
        db.execute("INSERT INTO capability_fts VALUES(?,?,?,?,?,?)", (f"f{i}", f"unrelated topic number{i}", "", "", "", ""))
    db.execute("INSERT INTO capabilities VALUES(?,?,?,?,?)", ("vault", "vault", "skill", "enabled",
                                                                json.dumps({"definition": {"frontmatter": {"description": "Vault desc"}}})))
    db.execute("INSERT INTO capability_fts VALUES(?,?,?,?,?,?)", ("vault", "rotate credentials vaultword", "", "", "", ""))
    db.execute("INSERT INTO capabilities VALUES(?,?,?,?,?)", ("off", "off", "skill", "disabled", "{}"))
    db.execute("INSERT INTO capability_fts VALUES(?,?,?,?,?,?)", ("off", "vaultword vaultword vaultword", "", "", "", ""))
    db.commit()
    db.close()


def _run(tmp_path: Path, *extra: str) -> str:
    cases = [
        {"split": "dev", "prompt": "zzqq xxyy", "expect": ["vault"]},
        {"split": "dev", "prompt": "nulla qui", "expect": []},
        {"split": "holdout", "prompt": "nulla qui", "expect": ["vault"]},
    ]
    (tmp_path / "cases.json").write_text(json.dumps({"cases": cases}), encoding="utf-8")
    (tmp_path / "trans.json").write_text(json.dumps({"zzqq xxyy": "vaultword"}), encoding="utf-8")
    return subprocess.run(["node", str(SCRIPT), str(tmp_path / "cases.json"), "--home", str(tmp_path), *extra],
                          capture_output=True, text=True, encoding="utf-8", check=True).stdout


def test_translation_lifts_recall_and_skips_negatives(tmp_path: Path) -> None:
    _index(tmp_path)
    out = _run(tmp_path, "--split", "dev", "--trans", str(tmp_path / "trans.json"), "--misses", "20")
    assert "positives 1" in out
    assert "orig: recall@3 0.00 (0/1)  recall@10 0.00 (0/1)  recall@20 0.00 (0/1)  recall@30 0.00 (0/1)" in out
    assert "orig+trad: recall@3 1.00 (1/1)" in out
    assert "MISS@20 orig: zzqq xxyy" in out
    assert "top5: (none)" in out
    assert "MISS@20 orig+trad" not in out  # disabled 'off' never appears; vault is found


def test_dump_writes_all_cases_with_pool(tmp_path: Path) -> None:
    _index(tmp_path)
    out_file = tmp_path / "dump.json"
    _run(tmp_path, "--split", "dev", "--trans", str(tmp_path / "trans.json"), "--dump", str(out_file))
    dump = json.loads(out_file.read_text(encoding="utf-8"))
    assert dump["split"] == "dev"
    assert [r["prompt"] for r in dump["rows"]] == ["zzqq xxyy", "nulla qui"]
    first, second = dump["rows"]
    assert first["trans"] == "vaultword" and first["expect"] == ["vault"]
    assert [p["name"] for p in first["pool"]] == ["vault"]
    assert first["pool"][0]["desc"] == "Vault desc"
    assert isinstance(first["pool"][0]["bm25"], float)
    assert second["expect"] == [] and second["pool"] == []


def test_holdout_split_is_separate(tmp_path: Path) -> None:
    _index(tmp_path)
    out = _run(tmp_path, "--split", "holdout")
    assert "split holdout  positives 1" in out
    assert "recall@3 0.00 (0/1)" in out
