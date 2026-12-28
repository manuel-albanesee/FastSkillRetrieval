"""Atomic publication of the base index: no reader may combine index A with sources B."""

import errno
import hashlib
import inspect
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from fastskillretrieval import (
    agent_index,
    agent_review,
    cli,
    compound,
    index_generations,
    registry,
)
from fastskillretrieval.agent_index import index_dir, init_index, sources_dir
from fastskillretrieval.distilled_index import build_distilled_index
from fastskillretrieval.registry import Registry


def _skill(home: Path, name: str, version: str) -> None:
    path = home / ".claude" / "skills" / name / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\nname: {name}\ndescription: review kubernetes ingress manifest staging cluster "
        f"{version}\n---\n# {name}\n\nReview the kubernetes ingress manifest, {version}.\n",
        encoding="utf-8",
    )


def _setup(tmp_path: Path):
    home, env = tmp_path / "home", {"FSR_HOME": str(tmp_path / "fsr")}
    _skill(home, "ingress-review", "alphaversion")
    init_index("claude", home=home, env=env)
    _skill(home, "ingress-review", "betaversion")
    return home, env


def _legacy_text(env) -> str:
    return (sources_dir("claude", env) / "ingress-review" / "SKILL.md").read_text("utf-8")


def test_interrupted_build_leaves_published_sources_untouched(tmp_path, monkeypatch):
    home, env = _setup(tmp_path)

    def fail(*args, **kwargs):
        raise OSError("interrupted")

    monkeypatch.setattr(agent_index, "build_registry", fail)
    with pytest.raises(OSError, match="interrupted"):
        init_index("claude", home=home, env=env)
    assert "alphaversion" in _legacy_text(env)


def test_index_stays_present_while_it_is_rebuilt(tmp_path, monkeypatch):
    home, env = _setup(tmp_path)
    seen = []
    real = agent_index.build_registry

    def observe(*args, **kwargs):
        seen.append(
            (
                "alphaversion" in _legacy_text(env),
                (index_dir("claude", env) / "index.json").is_file(),
            )
        )
        return real(*args, **kwargs)

    monkeypatch.setattr(agent_index, "build_registry", observe)
    init_index("claude", home=home, env=env)
    assert seen == [(True, True)]
    assert "betaversion" in _legacy_text(env)


# ---- shared helpers --------------------------------------------------------------------------

ROOT = Path(__file__).parents[1]
ASSETS = ROOT / "src" / "fastskillretrieval" / "assets"
HOOK = ASSETS / "fsr-hook.cjs"
PROMPT = "please review the kubernetes ingress manifest for the staging cluster"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is required for the hook")


def _version(home: Path, version: str) -> None:
    _skill(home, "ingress-review", version)


def _corpus(tmp_path: Path, fillers: int = 40):
    """alphaversion published twice over: enough unrelated rows for a strong lexical score."""
    home, env = tmp_path / "home", {"FSR_HOME": str(tmp_path / "fsr")}
    for number in range(fillers):
        path = home / ".claude" / "skills" / f"filler-{number}" / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text(
            f"---\nname: filler-{number}\ndescription: unrelated gardening topic number {number} "
            f"about soil and seeds\n---\nWater plant {number}.\n",
            encoding="utf-8",
        )
    _version(home, "alphaversion")
    return home, env, init_index("claude", home=home, env=env)


def _data(env) -> Path:
    return Path(env["FSR_HOME"])


def _generations(env) -> set[str]:
    root = index_generations.generations_root(_data(env), "claude")
    return {path.name for path in root.iterdir() if path.is_dir()}


def _active(env) -> str | None:
    generation = index_generations.active(_data(env), "claude")
    return generation.name if generation else None


def _read(env) -> str:
    """One Python read event: resolve once, then check index and definitions agree."""
    root = index_generations.data_home(_data(env), "claude")
    index = root / "index" / "claude"
    signature = json.loads((index / "index.json").read_text("utf-8"))["signature"]
    body = (root / "sources" / "claude" / "ingress-review" / "SKILL.md").read_text("utf-8")
    db = sqlite3.connect(index / "registry.sqlite3")
    try:
        row = db.execute(
            "SELECT f.description FROM capability_fts f "
            "JOIN capabilities c ON c.id=f.capability_id "
            "WHERE c.name='ingress-review'"
        ).fetchone()
    finally:
        db.close()
    versions = {v for v in ("alphaversion", "betaversion") for text in (body, row[0]) if v in text}
    assert len(versions) == 1, (signature, versions)
    return versions.pop()


def _hook(env, **extra) -> str:
    process = subprocess.run(
        [NODE, str(HOOK), "claude"],
        input=json.dumps({"prompt": PROMPT}),
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=True,
        env={**os.environ, "FSR_HOME": env["FSR_HOME"], "FSR_LEARNING_MODE": "off", **extra},
    )
    return (
        json.loads(process.stdout)["hookSpecificOutput"]["additionalContext"]
        if process.stdout
        else ""
    )


def _child(code: str, home: Path, env) -> subprocess.Popen:
    prelude = (
        "import os, sys, time\nfrom pathlib import Path\n"
        "from fastskillretrieval import agent_index, index_generations\n"
        "home, data = Path(sys.argv[1]), sys.argv[2]\n"
        "def run(): return agent_index.init_index('claude', home=home, env={'FSR_HOME': data})\n"
    )
    return subprocess.Popen(
        [sys.executable, "-c", prelude + code, str(home), env["FSR_HOME"]],
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


# ---- a reader during the publication ---------------------------------------------------------


@needs_node
def test_hook_reads_one_whole_generation_while_the_next_is_built(tmp_path, monkeypatch):
    home, env, first = _corpus(tmp_path)
    before = _hook(env)
    assert "alphaversion" in before and first["generation"] in before
    _version(home, "betaversion")
    seen = []
    real = agent_index.build_registry

    def observe(*args, **kwargs):
        seen.append(_hook(env))
        return real(*args, **kwargs)

    monkeypatch.setattr(agent_index, "build_registry", observe)
    second = init_index("claude", home=home, env=env)
    assert seen == [before]
    after = _hook(env)
    assert "betaversion" in after and "alphaversion" not in after and second["generation"] in after


# ---- killed writers --------------------------------------------------------------------------

KILL = {
    "after_staging": "agent_index.build_registry = lambda *a, **k: os._exit(9)\n",
    "during_build": "from fastskillretrieval import coding_taxonomy\n"
    "coding_taxonomy.index_facets = lambda *a, **k: os._exit(9)\n",
    "while_writing_pointer": "index_generations.os.fsync = lambda fd: os._exit(9)\n",
    "before_pointer": "index_generations.update_pointer = lambda *a, **k: os._exit(9)\n",
    "after_pointer": "index_generations.mirror = lambda *a, **k: os._exit(9)\n",
    "between_renames": "real = os.replace\nseen = []\n"
    "def die(a, b):\n"
    "    if str(b).endswith('.old'): seen.append(1)\n"
    "    real(a, b)\n"
    "    if len(seen) == 2: os._exit(9)\n"
    "index_generations.os.replace = die\n",
}


@pytest.mark.parametrize("point", KILL)
def test_killed_writer_leaves_a_coherent_index_and_is_cleaned_up(tmp_path, point):
    home, env, first = _corpus(tmp_path, fillers=2)
    _version(home, "betaversion")
    process = _child(KILL[point] + "run()\n", home, env)
    process.communicate(timeout=60)
    assert process.returncode == 9
    published = point in ("after_pointer", "between_renames")
    assert _read(env) == ("betaversion" if published else "alphaversion")
    assert (_active(env) == first["generation"]) is not published

    repaired = init_index("claude", home=home, env=env, if_stale=True)
    assert repaired["status"] == ("current" if published else "ok")
    assert _read(env) == "betaversion"
    assert index_generations.mirrored(_data(env), "claude", _active(env))
    assert "betaversion" in _legacy_text(env)
    # The killed writer's unpublished directory is gone; only published generations remain.
    assert _generations(env) == {first["generation"], _active(env)}
    assert not list(index_generations.generations_root(_data(env), "claude").glob("tmp*"))
    assert not list(_data(env).glob("*/claude.building")) and not list(
        _data(env).glob("*/claude.old")
    )


# ---- disk full and invalid builds ------------------------------------------------------------


def _full(*args, **kwargs):
    raise OSError(errno.ENOSPC, "No space left on device")


@pytest.mark.parametrize(
    "target",
    [
        (agent_index.shutil, "copytree"),
        (agent_index, "build_registry"),
        (index_generations.os, "fsync"),
        (index_generations.json, "dump"),
    ],
)
def test_disk_full_before_the_pointer_keeps_the_previous_generation(tmp_path, monkeypatch, target):
    home, env, first = _corpus(tmp_path, fillers=2)
    _version(home, "betaversion")
    monkeypatch.setattr(*target, _full)
    with pytest.raises(OSError, match="No space"):
        init_index("claude", home=home, env=env)
    monkeypatch.undo()
    assert _active(env) == first["generation"] and _generations(env) == {first["generation"]}
    assert _read(env) == "alphaversion" and "alphaversion" in _legacy_text(env)
    assert not list(index_generations.generations_root(_data(env), "claude").glob("tmp*"))


def test_disk_full_on_the_mirror_is_reported_and_repaired(tmp_path, monkeypatch):
    home, env, _ = _corpus(tmp_path, fillers=2)
    _version(home, "betaversion")
    real = shutil.copytree

    def copy(source, destination, *args, **kwargs):
        if str(destination).endswith(f"index{os.sep}claude.building"):
            _full()
        return real(source, destination, *args, **kwargs)

    monkeypatch.setattr(index_generations.shutil, "copytree", copy)
    summary = init_index("claude", home=home, env=env)
    monkeypatch.undo()
    assert summary["status"] == "ok" and "No space" in summary["mirror_error"]
    assert _read(env) == "betaversion" and "alphaversion" in _legacy_text(env)
    assert not list(_data(env).glob("*/claude.building"))
    current = init_index("claude", home=home, env=env, if_stale=True)
    assert current["status"] == "current" and "mirror_error" not in current
    assert current["rebuilt"] is False
    assert "betaversion" in _legacy_text(env)


@pytest.mark.parametrize("moment", [".old", "index/claude"])
def test_locked_file_during_the_mirror_swap_keeps_both_legacy_folders_old(
    tmp_path, monkeypatch, moment
):
    home, env, _ = _corpus(tmp_path, fillers=2)
    legacy_index = (index_dir("claude", env) / "index.json").read_text("utf-8")
    _version(home, "betaversion")
    real = os.replace

    def locked(source, destination):
        wanted = str(Path(destination)).replace(os.sep, "/")
        if wanted.endswith("index/claude.old" if moment == ".old" else moment) and str(
            source
        ).endswith("claude" if moment == ".old" else ".building"):
            raise PermissionError("in use")
        return real(source, destination)

    monkeypatch.setattr(index_generations.os, "replace", locked)
    summary = init_index("claude", home=home, env=env)
    monkeypatch.undo()
    assert "in use" in summary["mirror_error"] and _active(env) == summary["generation"]
    assert "alphaversion" in _legacy_text(env)
    assert (index_dir("claude", env) / "index.json").read_text("utf-8") == legacy_index


@pytest.mark.parametrize("damage", ["registry", "definition", "map"])
def test_a_generation_that_does_not_validate_is_never_published(tmp_path, monkeypatch, damage):
    home, env, first = _corpus(tmp_path, fillers=2)
    _version(home, "betaversion")
    real = index_generations.validate

    def corrupt(generation, agent):
        index = generation / "index" / agent
        if damage == "registry":
            data = bytearray((index / "registry.sqlite3").read_bytes())
            data[4096:] = b"\x07" * (len(data) - 4096)
            (index / "registry.sqlite3").write_bytes(bytes(data))
        elif damage == "definition":
            (generation / "sources" / agent / "ingress-review" / "SKILL.md").unlink()
        else:
            (index / "sources.json").write_text("{}", encoding="utf-8")
        real(generation, agent)

    monkeypatch.setattr(index_generations, "validate", corrupt)
    with pytest.raises((ValueError, sqlite3.DatabaseError)):
        init_index("claude", home=home, env=env)
    assert _active(env) == first["generation"] and _generations(env) == {first["generation"]}


# ---- two writers -----------------------------------------------------------------------------

HOLD = (
    "real = agent_index.build_registry\n"
    "def slow(*a, **k):\n"
    "    print('locked', flush=True)\n"
    "    sys.stdin = None\n"
    "    while not Path(data, 'go').exists(): time.sleep(0.02)\n"
    "    return real(*a, **k)\n"
    "agent_index.build_registry = slow\n"
    "run()\n"
)


def test_second_writer_waits_a_bounded_time_and_a_dead_one_frees_the_lock(tmp_path, monkeypatch):
    home, env, first = _corpus(tmp_path, fillers=2)
    _version(home, "betaversion")
    holder = _child(HOLD, home, env)
    try:
        assert holder.stdout.readline().strip() == "locked"
        monkeypatch.setattr(index_generations, "LOCK_SECONDS", 0.2)
        with pytest.raises(RuntimeError, match="index_busy"):
            init_index("claude", home=home, env=env)
        with pytest.raises(RuntimeError, match="index_busy"):
            index_generations.rollback(_data(env), "claude")
        # The blocked writer did not clean the running one's staging directory.
        assert len(_generations(env)) == 2 and _read(env) == "alphaversion"
    finally:
        holder.kill()
        holder.communicate()
    assert init_index("claude", home=home, env=env)["status"] == "ok"
    assert _read(env) == "betaversion" and _generations(env) == {first["generation"], _active(env)}


def test_two_concurrent_writers_publish_one_after_the_other(tmp_path):
    home, env, first = _corpus(tmp_path, fillers=2)
    _version(home, "betaversion")
    holder = _child(HOLD, home, env)
    assert holder.stdout.readline().strip() == "locked"
    other = _child("print(run()['generation'])\n", home, env)
    time.sleep(0.5)
    assert other.poll() is None
    (_data(env) / "go").write_text("", encoding="utf-8")
    holder.communicate(timeout=60)
    second, errors = other.communicate(timeout=60)
    assert holder.returncode == 0 and other.returncode == 0, errors
    pointer = json.loads(
        (index_generations.generations_root(_data(env), "claude") / "current.json").read_text()
    )
    assert pointer["generation"] == second.strip()
    assert set(pointer["retired"]) == {first["generation"], pointer["previous"]}
    assert _generations(env) == {second.strip(), *pointer["retired"]}


# ---- concurrent readers in real processes ----------------------------------------------------

NODE_READER = """
const fs = require('node:fs');
const hook = require(process.argv[1]);
const env = {FSR_HOME: process.argv[2], FSR_LEARNING_MODE: 'off'};
const counts = {alphaversion: 0, betaversion: 0, mixed: 0, empty: 0};
const tags = new Set();
while (!fs.existsSync(process.argv[3])) {
  const out = hook.run({prompt: process.argv[4]}, 'claude', env);
  const text = out?.hookSpecificOutput.additionalContext ?? '';
  const found = ['alphaversion', 'betaversion'].filter(v => text.includes(v));
  if (found.length !== 1) { counts[found.length ? 'mixed' : 'empty']++; continue; }
  counts[found[0]]++;
  const tag = /\\[index ([0-9a-f]{12})\\]/.exec(text)[1];
  const generation = /g\\/claude\\/([0-9a-f]{12})\\/sources/.exec(text)[1];
  tags.add([found[0], tag, generation].join(' '));
}
process.stdout.write(JSON.stringify({counts, tags: [...tags]}));
"""

PYTHON_READER = (
    "import json, sqlite3\n"
    "seen = {}\n"
    "while not Path(data, 'stop').exists():\n"
    "    v = _read({'FSR_HOME': data}); seen[v] = seen.get(v, 0) + 1\n"
    "print(json.dumps(seen))\n"
)


@needs_node
def test_concurrent_readers_never_mix_two_versions(tmp_path):
    home, env, first = _corpus(tmp_path)
    stop = _data(env) / "stop"
    node = subprocess.Popen(
        [NODE, "-e", NODE_READER, str(HOOK), env["FSR_HOME"], str(stop), PROMPT],
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    reader = _child(
        inspect.getsource(_read) + inspect.getsource(_data) + "import json, sqlite3\n"
        "from fastskillretrieval.index_generations import data_home\n" + PYTHON_READER,
        home,
        env,
    )
    published = {first["signature"][:12]: ("alphaversion", first["generation"])}
    built = {first["generation"]: "alphaversion"}
    try:
        for number in range(8):
            version = ("betaversion", "alphaversion")[number % 2]
            _version(home, version)
            summary = init_index("claude", home=home, env=env)
            built[summary["generation"]] = version
            published[summary["signature"][:12]] = (version, summary["generation"])
            time.sleep(0.05)
    finally:
        stop.write_text("", encoding="utf-8")
    result = json.loads(node.communicate(timeout=60)[0])
    python, errors = reader.communicate(timeout=60)
    assert reader.returncode == 0, errors
    assert result["counts"]["mixed"] == 0 and result["counts"]["empty"] == 0
    assert result["counts"]["alphaversion"] and result["counts"]["betaversion"]
    for entry in result["tags"]:
        version, tag, generation = entry.split()
        assert built[generation] == version
    assert set(json.loads(python)) == {"alphaversion", "betaversion"}


# ---- rollback and retention ------------------------------------------------------------------


@needs_node
def test_rollback_restores_the_same_query_and_body(tmp_path, monkeypatch, capsys):
    home, env, first = _corpus(tmp_path)
    before = _hook(env)
    _version(home, "betaversion")
    second = init_index("claude", home=home, env=env)
    assert "betaversion" in _hook(env)
    monkeypatch.setenv("FSR_HOME", env["FSR_HOME"])
    assert cli.main(["rollback-index", "--agent", "claude"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert (
        result["generation"] == first["generation"] and result["replaced"] == second["generation"]
    )
    assert _hook(env) == before
    assert "alphaversion" in _legacy_text(env)
    # A second rollback goes back to what the first one replaced.
    assert index_generations.rollback(_data(env), "claude")["generation"] == second["generation"]


def test_rollback_skips_a_damaged_generation_and_reports_when_none_is_left(tmp_path):
    home, env, first = _corpus(tmp_path, fillers=2)
    assert index_generations.rollback(_data(env), "claude")["reason"] == "no_previous_generation"
    second = init_index("claude", home=home, env=env)
    third = init_index("claude", home=home, env=env)
    damaged = index_generations.generations_root(_data(env), "claude") / second["generation"]
    (damaged / "sources" / "claude" / "ingress-review" / "SKILL.md").unlink()
    result = index_generations.rollback(_data(env), "claude")
    assert result["generation"] == first["generation"] and result["replaced"] == third["generation"]


def _age(env, seconds: float) -> None:
    path = index_generations.generations_root(_data(env), "claude") / "current.json"
    pointer = json.loads(path.read_text("utf-8"))
    pointer["retired"] = {name: since - seconds for name, since in pointer["retired"].items()}
    path.write_text(json.dumps(pointer), encoding="utf-8")


def test_only_generations_retired_past_the_grace_period_are_removed(tmp_path, monkeypatch):
    home, env, first = _corpus(tmp_path, fillers=2)
    second = init_index("claude", home=home, env=env)
    third = init_index("claude", home=home, env=env)
    everything = {first["generation"], second["generation"], third["generation"]}
    _age(env, index_generations.GRACE_SECONDS - 60)
    with index_generations.writer_lock(_data(env), "claude"):
        pass
    assert _generations(env) == everything
    _age(env, 120)

    def locked(source, destination):
        raise PermissionError("in use")

    with monkeypatch.context() as patch:  # Windows: an open file keeps the whole directory
        patch.setattr(index_generations.os, "replace", locked)
        with index_generations.writer_lock(_data(env), "claude"):
            pass
    assert _generations(env) == everything
    with index_generations.writer_lock(_data(env), "claude"):
        pass
    # The previous generation stays however old it is.
    assert _generations(env) == {second["generation"], third["generation"]}


def test_unreadable_history_deletes_nothing_and_restarts_the_grace_period(tmp_path):
    home, env, first = _corpus(tmp_path, fillers=2)
    second = init_index("claude", home=home, env=env)
    pointer = index_generations.generations_root(_data(env), "claude") / "current.json"
    pointer.write_text("{", encoding="utf-8")
    third = init_index("claude", home=home, env=env, if_stale=True)
    assert third["status"] == "ok"
    everything = {first["generation"], second["generation"], third["generation"]}
    assert _generations(env) == everything
    assert set(json.loads(pointer.read_text())["retired"]) == everything - {third["generation"]}


# ---- compatibility ---------------------------------------------------------------------------


def _break(env, how: str, tmp_path: Path) -> None:
    root = index_generations.generations_root(_data(env), "claude")
    pointer = root / "current.json"
    name = json.loads(pointer.read_text())["generation"]
    if how == "missing":
        pointer.unlink()
    elif how == "corrupt":
        pointer.write_text("null", encoding="utf-8")
    elif how == "bad_name":
        pointer.write_text(json.dumps({"version": 1, "generation": "../" + name}), encoding="utf-8")
    elif how == "unknown_version":
        pointer.write_text(json.dumps({"version": 2, "generation": name}), encoding="utf-8")
    elif how == "gone":
        shutil.rmtree(root / name)
    elif how == "linked_sources":
        folder = root / name / "sources" / "claude"
        folder.rename(tmp_path / "elsewhere")
        folder.symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    elif how == "missing_summary":
        (root / name / "index" / "claude" / "index.json").unlink()
    elif how == "linked_root":
        root.rename(tmp_path / "moved")
        root.symlink_to(tmp_path / "moved", target_is_directory=True)
    elif how == "foreign_name":
        shutil.copytree(root / name, root / "backup")
        pointer.write_text(json.dumps({"version": 1, "generation": "backup"}), encoding="utf-8")
    elif how == "linked_map":
        sources_map = root / name / "index" / "claude" / "sources.json"
        sources_map.rename(tmp_path / "map.json")
        sources_map.symlink_to(tmp_path / "map.json")
    elif how == "linked_journal":
        (tmp_path / "journal").write_bytes(b"")
        (root / name / "index" / "claude" / "registry.sqlite3-wal").symlink_to(tmp_path / "journal")
    else:  # structurally fine, unreadable database: the hook only finds out when it queries it
        (root / name / "index" / "claude" / "registry.sqlite3").write_bytes(b"not a database" * 100)


@needs_node
@pytest.mark.parametrize(
    "how",
    [
        "missing",
        "corrupt",
        "bad_name",
        "unknown_version",
        "gone",
        "linked_sources",
        "linked_journal",
        "missing_summary",
        "linked_map",
        "linked_root",
        "foreign_name",
        "bad_database",
    ],
)
def test_readers_fall_back_to_the_legacy_layout(tmp_path, how):
    home, env, _ = _corpus(tmp_path)
    expected = _hook(env)
    _break(env, how, tmp_path)
    if how != "bad_database":
        assert index_generations.data_home(_data(env), "claude") == _data(env)
    context = _hook(env)
    assert "alphaversion" in context and "g/claude/" not in context
    assert context.split("\n")[0] == expected.split("\n")[0]


@needs_node
def test_hook_without_the_resolver_asset_uses_the_legacy_layout(tmp_path):
    home, env, _ = _corpus(tmp_path)
    alone = tmp_path / "hooks"
    alone.mkdir()
    shutil.copy2(HOOK, alone / HOOK.name)
    process = subprocess.run(
        [NODE, str(alone / HOOK.name), "claude"],
        input=json.dumps({"prompt": PROMPT}),
        text=True,
        capture_output=True,
        check=True,
        encoding="utf-8",
        env={
            **os.environ,
            "FSR_HOME": env["FSR_HOME"],
            "FSR_LEARNING_MODE": "off",
            "FSR_CODING_TAXONOMY": "0",
        },
    )
    assert "alphaversion" in process.stdout and "g/claude/" not in process.stdout


@needs_node
def test_session_banner_reads_the_active_generation(tmp_path):
    home, env, first = _corpus(tmp_path, fillers=2)
    shutil.rmtree(index_dir("claude", env))
    process = subprocess.run(
        [NODE, str(HOOK), "claude"],
        input=json.dumps({"hook_event_name": "SessionStart"}),
        text=True,
        capture_output=True,
        check=True,
        encoding="utf-8",
        env={**os.environ, "FSR_HOME": env["FSR_HOME"], "FSR_LEARNING_MODE": "off"},
    )
    assert first["signature"][:12] in json.loads(process.stdout)["systemMessage"]


def test_first_if_stale_on_a_legacy_only_home_publishes_a_generation(tmp_path):
    home, env, _ = _corpus(tmp_path, fillers=2)
    shutil.rmtree(_data(env) / "g")
    summary = init_index("claude", home=home, env=env, if_stale=True)
    assert summary["status"] == "ok" and _active(env) == summary["generation"]
    assert init_index("claude", home=home, env=env, if_stale=True)["status"] == "current"


@needs_node
def test_distillation_catalogue_comes_from_the_active_generation(tmp_path):
    home, env, first = _corpus(tmp_path, fillers=2)
    # A legacy mirror that lags behind must not feed the catalogue.
    (sources_dir("claude", env) / "ingress-review" / "SKILL.md").write_text(
        "stale", encoding="utf-8"
    )
    (tmp_path / "project").mkdir()
    script = """
const {DatabaseSync} = require('node:sqlite');
const {workflow} = require(process.argv[1]);
const db = new DatabaseSync(':memory:');
const open = file => new DatabaseSync(file, {readOnly: true});
const pipeline = workflow(db, 's', process.argv[2], open);
const run = pipeline.begin('auto', process.argv[3]);
const item = run.catalog.find(i => i.id === 'ingress-review');
while (run.phase === 'distill') {
  const batch = pipeline.start('reviewer');
  const cards = batch.sources.map(source => ({id: source.id, source_sha256: source.source_sha256,
    summary: 'Summary', use_when: ['when'], avoid_when: [], prerequisites: [], keywords: [],
    examples_it: ['esempio'], examples_en: ['example']}));
  pipeline.submit({stage: 'distill', batch_id: batch.batch_id, cards}, true);
}
process.stdout.write([item.source_sha256, run.phase, run.receipts.length].join(' '));
"""
    out = subprocess.run(
        [
            NODE,
            "-e",
            script,
            str(ASSETS / "fsr-distillation.cjs"),
            env["FSR_HOME"],
            str(tmp_path / "project"),
        ],
        capture_output=True,
        text=True,
        check=True,
        encoding="utf-8",
    ).stdout
    generation = index_generations.active(_data(env), "claude")
    definition = generation / "sources" / "claude" / "ingress-review" / "SKILL.md"
    assert out == f"{hashlib.sha256(definition.read_bytes()).hexdigest()} review 3"


def test_reviews_are_judged_against_the_newly_staged_definition(tmp_path):
    home, env = tmp_path / "home", {"FSR_HOME": str(tmp_path / "fsr")}
    agent = home / ".claude" / "agents" / "checker.md"
    agent.parent.mkdir(parents=True)
    text = (
        "---\nname: checker\ndescription: check the deployment plan for mistakes {}\n"
        "---\nCheck it.\n"
    )
    agent.write_text(text.format("first"), encoding="utf-8")
    init_index("claude", home=home, env=env)
    reviewed = "Validate rollout manifests for mistakes before they are applied to the cluster"
    assert (
        agent_review.apply("claude", "agent--checker", reviewed, "plan checker", 3, 4, env=env)[
            "status"
        ]
        == "ok"
    )
    assert agent_review.show("claude", "agent--checker", env)["description"].endswith("first")

    def description() -> str:
        db = sqlite3.connect(index_dir("claude", env) / "registry.sqlite3")
        try:
            return db.execute("SELECT description FROM capability_fts").fetchone()[0]
        finally:
            db.close()

    init_index("claude", home=home, env=env)
    assert "rollout manifests" in description()
    agent.write_text(text.format("second"), encoding="utf-8")
    init_index("claude", home=home, env=env)
    assert (
        "rollout manifests" not in description()
    )  # stale review: the previous generation must not vouch for it
    assert agent_review.list_agents("claude", env)[0]["status"] == "stale"


def test_compound_index_is_built_where_the_readers_look(tmp_path, monkeypatch):
    home, env, _ = _corpus(tmp_path, fillers=2)
    built = []

    def build(directory, model):
        built.append(directory)
        (directory / "compound.sqlite3").write_bytes(b"side index")

    monkeypatch.setattr(compound, "build", build)
    shutil.rmtree(index_dir("claude", env))
    index_dir("claude", env).mkdir()
    compound.build_published(index_dir("claude", env), tmp_path)
    generation = index_generations.active(_data(env), "claude")
    assert built == [generation / "index" / "claude"]
    assert (index_dir("claude", env) / "compound.sqlite3").read_bytes() == b"side index"
    registry = "registry.sqlite3"
    assert (index_dir("claude", env) / registry).stat().st_mtime_ns == (
        built[0] / registry
    ).stat().st_mtime_ns
    isolated = tmp_path / "isolated"
    isolated.mkdir()
    compound.build_published(isolated, tmp_path)
    assert built[-1] == isolated
    compound.build_published(sources_dir("claude", env), tmp_path)
    assert built[-1] == sources_dir("claude", env)  # only <home>/index/<agent> follows the pointer


def test_a_plain_journal_file_does_not_disqualify_the_generation(tmp_path):
    home, env, first = _corpus(tmp_path, fillers=2)
    generation = index_generations.active(_data(env), "claude")
    (generation / "index" / "claude" / "registry.sqlite3-journal").write_bytes(b"")
    assert _active(env) == first["generation"]


def test_pointer_replacement_is_retried_while_a_reader_holds_it(tmp_path, monkeypatch):
    home, env, first = _corpus(tmp_path, fillers=2)
    real, refusals = os.replace, [None] * 3

    def busy(source, destination):
        if Path(destination).name == "current.json" and refusals:
            refusals.pop()
            raise PermissionError("in use")
        return real(source, destination)

    monkeypatch.setattr(index_generations.os, "replace", busy)
    second = init_index("claude", home=home, env=env)
    assert not refusals and _active(env) == second["generation"]
    refusals = [None] * 1000
    monkeypatch.setattr(index_generations.time, "sleep", lambda _: None)
    with pytest.raises(PermissionError):
        init_index("claude", home=home, env=env)
    monkeypatch.undo()
    assert _active(env) == second["generation"] and len(_generations(env)) == 2


def _refuse_removal(patch):
    def refuse(*args, **kwargs):
        raise PermissionError("in use")

    patch.setattr(os, "unlink", refuse)
    patch.setattr(os, "rmdir", refuse)


def test_a_failed_cleanup_does_not_hide_why_the_build_failed(tmp_path, monkeypatch):
    home, env, first = _corpus(tmp_path, fillers=2)

    def fail(*args, **kwargs):
        _refuse_removal(monkeypatch)
        _full()

    monkeypatch.setattr(agent_index, "build_registry", fail)
    with pytest.raises(OSError, match="No space"):
        init_index("claude", home=home, env=env)
    monkeypatch.undo()
    assert _active(env) == first["generation"]


def test_files_that_cannot_be_deleted_are_left_for_the_next_writer(tmp_path, monkeypatch):
    home, env, first = _corpus(tmp_path, fillers=2)
    second = init_index("claude", home=home, env=env)
    third = init_index("claude", home=home, env=env)
    _age(env, index_generations.GRACE_SECONDS + 60)
    with monkeypatch.context() as patch:
        _refuse_removal(patch)
        index_generations.collect_garbage(_data(env), "claude")
    root = index_generations.generations_root(_data(env), "claude")
    assert (root / f"{first['generation']}.trash").is_dir()
    with index_generations.writer_lock(_data(env), "claude"):
        pass
    assert _generations(env) == {second["generation"], third["generation"]}


def test_rollback_prefers_the_most_recently_retired_generation(tmp_path):
    home, env, _ = _corpus(tmp_path, fillers=2)
    builds = [init_index("claude", home=home, env=env)["generation"] for _ in range(3)]
    root = index_generations.generations_root(_data(env), "claude")
    (root / builds[1] / "index" / "claude" / "index.json").unlink()  # the previous one
    assert index_generations.rollback(_data(env), "claude")["generation"] == builds[0]


def test_summary_reports_the_elapsed_time(tmp_path):
    started = time.time()
    _, env, summary = _corpus(tmp_path, fillers=1)
    assert 0 <= summary["seconds"] <= time.time() - started + 0.1
    stored = json.loads((index_dir("claude", env) / "index.json").read_text("utf-8"))
    assert stored["seconds"] == summary["seconds"] and stored["generation"] == summary["generation"]


def test_cli_without_a_command_shows_the_usage():
    with pytest.raises(SystemExit):
        cli.main([])


@needs_node
def test_asking_for_a_distilled_index_that_is_absent_still_reads_the_generation(tmp_path):
    home, env, first = _corpus(tmp_path)
    (tmp_path / "project").mkdir()
    process = subprocess.run(
        [NODE, str(HOOK), "claude"],
        input=json.dumps({"prompt": PROMPT, "cwd": str(tmp_path / "project")}),
        text=True,
        capture_output=True,
        check=True,
        encoding="utf-8",
        env={
            **os.environ,
            "FSR_HOME": env["FSR_HOME"],
            "FSR_LEARNING_MODE": "off",
            "FSR_DISTILLED_INDEX": "1",
        },
    )
    assert first["generation"] in process.stdout


def test_distilled_build_writes_one_copy_and_no_pointer_of_its_own(tmp_path):
    home, env, _ = _corpus(tmp_path, fillers=1)
    project = tmp_path / "project"
    project.mkdir()
    summary = build_distilled_index(project, home=home, env=env)
    target = project / ".fsr" / "experimental-index" / "g" / summary["generation"]
    assert not (target / "g").exists()
    assert (target / "index" / "claude" / "registry.sqlite3").is_file()


# ---- corrections: stable identities, durability, diagnostics ---------------------------------


def _identities(index: Path) -> dict[str, tuple[str, str]]:
    db = sqlite3.connect(index / "registry.sqlite3")
    try:
        return {
            name: (identity, scope)
            for name, identity, scope in db.execute("SELECT name,id,scope FROM capabilities")
        }
    finally:
        db.close()


def test_capability_ids_stay_the_same_across_generations(tmp_path):
    home, env, _ = _corpus(tmp_path, fillers=2)
    first = _identities(index_generations.data_home(_data(env), "claude") / "index" / "claude")
    second_summary = init_index("claude", home=home, env=env)
    second = index_generations.data_home(_data(env), "claude")
    assert second.name == second_summary["generation"]
    assert _identities(second / "index" / "claude") == first


def test_registry_opens_the_legacy_copy(tmp_path):
    _, env, _ = _corpus(tmp_path, fillers=2)
    store = Registry(index_dir("claude", env), sources_dir("claude", env))
    try:
        found = store.call("inventory", "s", offset=0, limit=20)
    finally:
        store.close()
    assert found["status"] == "ok" and found["total"] == 3


def test_definitions_are_on_disk_before_the_pointer_moves(tmp_path, monkeypatch):
    home, env = _setup(tmp_path)
    events = []
    real_sync, real_pointer = os.fsync, index_generations.update_pointer

    def sync(descriptor):
        info = os.fstat(descriptor)
        events.append((info.st_dev, info.st_ino))
        real_sync(descriptor)

    def pointer(*args, **kwargs):
        events.append("pointer")
        real_pointer(*args, **kwargs)

    monkeypatch.setattr(os, "fsync", sync)
    monkeypatch.setattr(index_generations, "update_pointer", pointer)
    summary = init_index("claude", home=home, env=env)
    generation = index_generations.generations_root(_data(env), "claude") / summary["generation"]
    index = generation / "index" / "claude"
    needed = [index / name for name in ("registry.sqlite3", "sources.json", "index.json")]
    needed.append(generation / "sources" / "claude" / "ingress-review" / "SKILL.md")
    if os.name != "nt":  # the directory entries too
        needed += [index, generation, generation.parent]
    before = set(events[: events.index("pointer")])
    for file in needed:
        info = file.stat()
        assert (info.st_dev, info.st_ino) in before, file


def test_failed_sync_leaves_the_previous_generation_active(tmp_path, monkeypatch):
    home, env = _setup(tmp_path)
    before = _active(env)

    def full(descriptor):
        raise OSError(errno.ENOSPC, "no space left")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(OSError, match="no space"):
        init_index("claude", home=home, env=env)
    assert _active(env) == before


@pytest.mark.skipif(os.name == "nt", reason="Windows skips read-only copies")
def test_a_file_that_cannot_be_opened_for_sync_stops_the_publication(tmp_path, monkeypatch):
    home, env = _setup(tmp_path)
    before = _active(env)
    real = index_generations.sync

    def denied(generation):
        def refuse(*args, **kwargs):
            raise PermissionError(errno.EACCES, "denied")

        with monkeypatch.context() as patch:
            patch.setattr(os, "open", refuse)
            real(generation)

    monkeypatch.setattr(index_generations, "sync", denied)
    with pytest.raises(PermissionError):
        init_index("claude", home=home, env=env)
    assert _active(env) == before


@needs_node
def test_diagnose_reads_the_active_generation_not_the_legacy_copy(tmp_path):
    _, env, _ = _corpus(tmp_path)
    shutil.rmtree(index_dir("claude", env))
    script = (
        "const hook = require(process.argv[1]);"
        "const env = {FSR_HOME: process.argv[2], FSR_LEARNING_MODE: 'off'};"
        "const out = hook.diagnose({prompt: process.argv[3]}, 'claude', env);"
        "process.stdout.write(JSON.stringify(out));"
    )
    process = subprocess.run(
        [NODE, "-e", script, str(HOOK), env["FSR_HOME"], PROMPT],
        capture_output=True,
        check=True,
        text=True,
        encoding="utf-8",
    )
    rows = json.loads(process.stdout)
    assert rows and rows[0]["id"] == "ingress-review" and rows[0]["reason"] is None


# ---- Windows path limit ----------------------------------------------------------------------


@pytest.mark.parametrize("where", ["snapshot", "staged_copy"])
def test_a_definition_beyond_the_path_limit_is_skipped_alone(tmp_path, monkeypatch, where):
    home, env = tmp_path / "home", {"FSR_HOME": str(tmp_path / "fsr")}
    for name in ("short-skill", "deep-skill"):
        _skill(home, name, "alphaversion")
    # <home>/g/claude/<12>: every generation has a path of this length.
    generation = tmp_path / "fsr" / "g" / "claude" / ("0" * 12)
    staged = generation / "sources" / "claude" / "deep-skill"
    snapshot = generation / "index" / "claude" / "packages" / ("0" * 24) / ("0" * 64)
    limit = len(str(snapshot / "SKILL.md")) + 40
    base = snapshot if where == "snapshot" else staged
    length = limit - len(str(base)) - 1  # one character per separator
    deep = home / ".claude" / "skills" / "deep-skill" / ("d" * (length - 2)) / "f"  # at limit
    deep.parent.mkdir()
    deep.write_text("nested resource", encoding="utf-8")
    monkeypatch.setattr(registry, "MAX_PATH", limit)

    summary = init_index("claude", home=home, env=env)

    assert summary["skipped"] == [{"name": "deep-skill", "reason": "path_too_long"}]
    assert summary["status"] == "ok" and summary["published"] == 1
    assert _active(env) == summary["generation"] and len(summary["generation"]) == 12
    copy = index_generations.active(_data(env), "claude") / "sources" / "claude" / "deep-skill"
    assert copy.exists() is (where == "snapshot")  # an uncopyable one is not even staged


def test_the_path_limit_is_inclusive_and_covers_staging(monkeypatch):
    state, identity, revision = Path("/s"), "i" * 24, "r" * 64
    longest = len(str(state / "packages" / identity / revision / "f"))
    for limit, expected in ((longest, True), (longest + 1, False), (None, False)):
        monkeypatch.setattr(registry, "MAX_PATH", limit)
        assert registry.snapshot_too_long(state, identity, revision, ["f"]) is expected
    short = ("i", "r")  # here the staging folder is the longer of the two
    monkeypatch.setattr(registry, "MAX_PATH", len(str(state / "staging" / ("0" * 32) / "f")))
    assert registry.snapshot_too_long(state, *short, ["f"])


def test_ignored_folders_do_not_count_against_the_path_limit(tmp_path, monkeypatch):
    skill = tmp_path / "source"
    (skill / "node_modules").mkdir(parents=True)
    (skill / "SKILL.md").write_text("x", encoding="utf-8")
    (skill / "node_modules" / ("n" * 60)).write_text("x", encoding="utf-8")
    target, skipped = tmp_path / "staged", []
    monkeypatch.setattr(registry, "MAX_PATH", len(str(target / "source" / "SKILL.md")) + 1)
    source = agent_index.Source("skill", "source", "user", skill)
    assert list(agent_index.stage([source], target, skipped=skipped)) == ["source"]
    assert not skipped
