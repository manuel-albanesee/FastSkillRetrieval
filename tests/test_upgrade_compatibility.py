"""Upgrade from FSR 0.4.2, and return to it, in temporary homes. Claude and Codex separately.

The git history may be absent (CI), so ``fixtures/upgrade_042`` holds what 0.4.2 (a7e1d30) left
behind: its hook verbatim (the old reader), the two index tables that hook reads, the hook entries
its installer wrote and its learning schema. No client is started: the hooks run under node.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest

from fastskillretrieval import index_generations, learning_agents, learning_control
from fastskillretrieval.agent_index import init_index
from fastskillretrieval.install_agent import MARKER, PLUGIN_DIRS, install, uninstall

FIXTURE = Path(__file__).parent / "fixtures" / "upgrade_042"
CLIENTS = ("claude", "codex")
CONFIG = {"claude": (".claude", "settings.json"), "codex": (".codex", "hooks.json")}
PROMPT = "please deploy the alpha kubernetes ingress manifest to the staging cluster"
OLD_BODY = "LEGACY-ALPHA-BODY"
DESCRIPTION = "Deploy the alpha kubernetes ingress manifest to the staging cluster safely."

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is required")


class Box:
    """One user: a home, an FSR_HOME and the environment the installer and indexer get."""

    def __init__(self, root: Path, name: str = "u"):
        self.home = root / name / "home"
        self.fsr = root / name / "fsr"
        self.env = {"FSR_HOME": str(self.fsr)}
        self.home.mkdir(parents=True)

    def config(self, client: str) -> Path:
        return self.home.joinpath(*CONFIG[client])

    def read(self, client: str) -> dict:
        return json.loads(self.config(client).read_text(encoding="utf-8"))

    def write(self, client: str, value: dict) -> None:
        self.config(client).parent.mkdir(parents=True, exist_ok=True)
        self.config(client).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    @property
    def hook(self) -> Path:
        return self.fsr / "hooks" / MARKER


def _skill(base: Path, client: str, name: str, body: str) -> None:
    path = base / f".{client}" / "skills" / name / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\nname: {name}\ndescription: {DESCRIPTION}\n---\n{body}\n", encoding="utf-8"
    )


def _fillers(box: Box, client: str) -> None:
    """Unrelated skills: BM25 needs a corpus before any match is strong enough to be named."""
    for number in range(25):
        path = box.home / f".{client}" / "skills" / f"filler-{number}" / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"---\nname: filler-{number}\ndescription: Unrelated archival topic number {number} "
            "about pottery glazing and kiln schedules.\n---\nPottery.\n",
            encoding="utf-8",
        )


def _foreign(box: Box, client: str) -> dict:
    """Somebody else's settings, which every step must leave as they are."""
    events = ("UserPromptSubmit", "Stop", "Notification")
    value = {
        "model": "keep-me",
        "env": {"KEEP": "1", PLUGIN_DIRS: str(box.home / "their-mod")},
        "hooks": {
            event: [{"hooks": [{"type": "command", "command": f"echo foreign {event}"}]}]
            for event in events
        },
    }
    return value


def _legacy_index(box: Box, client: str) -> None:
    index, sources = box.fsr / "index" / client, box.fsr / "sources" / client
    index.mkdir(parents=True)
    with closing(sqlite3.connect(index / "registry.sqlite3")) as db:
        db.executescript((FIXTURE / "registry.sql").read_text(encoding="utf-8"))
        with db:
            for number in range(300):
                identity = f"f{number}"
                db.execute(
                    "INSERT INTO capabilities VALUES(?,?,'skill','x','y','validated','enabled',"
                    "'','{}','SKILL.md')",
                    (identity, f"filler{number}"),
                )
                db.execute(
                    "INSERT INTO capability_fts VALUES(?,?,'','','','')",
                    (identity, f"unrelated topic number{number}"),
                )
    entry = {"alpha-deploy": {"kind": "skill", "name": "alpha-deploy", "origin": "user"}}
    (index / "sources.json").write_text(json.dumps(entry), encoding="utf-8")
    summary = {"status": "ok", "agent": client, "signature": "0" * 64, "published": 1}
    (index / "index.json").write_text(json.dumps(summary), encoding="utf-8")
    (sources / "alpha-deploy").mkdir(parents=True)
    shutil.copy2(box.home / f".{client}" / "skills" / "alpha-deploy" / "SKILL.md",
                 sources / "alpha-deploy" / "SKILL.md")


def _install_042(box: Box, client: str) -> dict:
    """Leave the box as the 0.4.2 installer and first index did. Returns the foreign settings."""
    _skill(box.home, client, "alpha-deploy", OLD_BODY)
    _fillers(box, client)
    foreign = _foreign(box, client)
    box.hook.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(FIXTURE / MARKER, box.hook)
    ours = json.loads((FIXTURE / f"{client}.json").read_text(encoding="utf-8"))
    config = json.loads(json.dumps(foreign))
    for event, entries in ours["hooks"].items():
        for entry in entries:
            for hook in entry["hooks"]:
                hook["command"] = hook["command"].replace("@HOOK@", str(box.hook))
        config["hooks"].setdefault(event, []).extend(entries)
    if "env" in ours:
        mod = box.fsr / "mods" / "fsr-agent-listing"
        mod.mkdir(parents=True)
        config["env"][PLUGIN_DIRS] += os.pathsep + str(mod)
    box.write(client, config)
    if client == "claude":
        learning_agents.commands(box.home)
        learning_agents.profiles(box.home, box.env)
    _legacy_index(box, client)
    return foreign


def _hook(box: Box, client: str, script: Path | None = None, cwd: Path | None = None,
          prompt: str = PROMPT, **extra: str) -> str:
    """The additional context one hook adds, in a fresh session."""
    _hook.session = getattr(_hook, "session", 0) + 1
    event = {"prompt": prompt, "session_id": f"s{_hook.session}", "cwd": str(cwd or box.home)}
    env = {key: value for key, value in os.environ.items() if not key.startswith("FSR_")}
    env.update(FSR_HOME=str(box.fsr), FSR_UI="off", **extra)
    if script:  # the 0.4.2 hook alone: its learning and Claude-only filters have their own assets
        env.update(FSR_LEARNING_MODE="off", FSR_INTENT_MODE="off", FSR_CODING_TAXONOMY="0")
    process = subprocess.run(
        ["node", str(script or box.hook), client], input=json.dumps(event), text=True,
        encoding="utf-8", capture_output=True, env=env, check=True,
    )
    if not process.stdout.strip():
        return ""
    return json.loads(process.stdout).get("hookSpecificOutput", {}).get("additionalContext", "")


def _ours(config: dict) -> dict[str, int]:
    return {
        event: count
        for event, entries in config.get("hooks", {}).items()
        if (count := sum(MARKER in json.dumps(entry) for entry in entries))
    }


def _init(box: Box, client: str, **options) -> dict:
    result = init_index(client, home=box.home, env=box.env, if_stale=True, **options)
    assert result["status"] in ("ok", "current"), result
    return result


@pytest.mark.parametrize("client", CLIENTS)
def test_clean_install(short_path, client):
    box = Box(short_path)
    _skill(box.home, client, "alpha-deploy", OLD_BODY)
    _fillers(box, client)

    install(client, home=box.home, env=box.env)
    _init(box, client)

    assert set(_ours(box.read(client))) >= {"UserPromptSubmit"}
    assert OLD_BODY in _hook(box, client)


@pytest.mark.parametrize("client", CLIENTS)
def test_upgrade_keeps_foreign_settings_and_reads_the_legacy_index(short_path, client):
    box = Box(short_path)
    foreign = _install_042(box, client)
    assert OLD_BODY in _hook(box, client, script=FIXTURE / MARKER), "the 0.4.2 fixture works"

    install(client, home=box.home, env=box.env)

    config = box.read(client)
    assert set(_ours(config).values()) == {1}, "one FSR entry per event, none duplicated"
    for event, entries in foreign["hooks"].items():
        assert [e for e in config["hooks"][event] if MARKER not in json.dumps(e)] == entries
    assert config["model"] == "keep-me" and config["env"]["KEEP"] == "1"
    assert config["env"][PLUGIN_DIRS].split(os.pathsep)[0] == str(box.home / "their-mod")
    assert index_generations.active(box.fsr, client) is None
    assert OLD_BODY in _hook(box, client), "the new hook reads the 0.4.2 index before any rebuild"


@pytest.mark.parametrize("client", CLIENTS)
def test_first_index_after_upgrade_and_return_to_042(short_path, client):
    box = Box(short_path)
    _install_042(box, client)
    install(client, home=box.home, env=box.env)
    _skill(box.home, client, "alpha-deploy", "NEW-ALPHA-BODY")

    result = _init(box, client)

    assert result["rebuilt"] and "mirror_error" not in result
    assert index_generations.active(box.fsr, client).name == result["generation"]
    assert "NEW-ALPHA-BODY" in _hook(box, client)
    old = _hook(box, client, script=FIXTURE / MARKER)
    assert "NEW-ALPHA-BODY" in old, "the 0.4.2 hook reads the mirror written by this version"


@pytest.mark.parametrize("client", CLIENTS)
def test_index_rollback_after_upgrade(short_path, client):
    box = Box(short_path)
    _install_042(box, client)
    install(client, home=box.home, env=box.env)
    first = _init(box, client)
    # The 0.4.2 index is not a generation: nothing to go back to after the first rebuild.
    assert index_generations.rollback(box.fsr, client)["reason"] == "no_previous_generation"
    _skill(box.home, client, "alpha-deploy", "NEW-ALPHA-BODY")
    _init(box, client)

    result = index_generations.rollback(box.fsr, client)

    assert result["status"] == "ok" and result["generation"] == first["generation"]
    for script in (None, FIXTURE / MARKER):
        context = _hook(box, client, script=script)
        assert OLD_BODY in context and "NEW-ALPHA-BODY" not in context


@pytest.mark.parametrize("client", CLIENTS)
def test_upgrade_again_after_042_needs_init_index(short_path, client):
    """0.4.2 rebuilds the legacy folders only: the generation pointer stays where it was."""
    box = Box(short_path)
    _install_042(box, client)
    install(client, home=box.home, env=box.env)
    _init(box, client)
    _skill(box.home, client, "alpha-deploy", "BUILT-BY-042")
    shutil.copy2(box.home / f".{client}" / "skills" / "alpha-deploy" / "SKILL.md",
                 box.fsr / "sources" / client / "alpha-deploy" / "SKILL.md")

    assert OLD_BODY in _hook(box, client), "still the generation published before the return"
    _init(box, client)

    assert "BUILT-BY-042" in _hook(box, client)
    assert "BUILT-BY-042" in _hook(box, client, script=FIXTURE / MARKER)


@pytest.mark.parametrize("client", CLIENTS)
def test_reinstall_is_idempotent_and_uninstall_leaves_only_foreign_settings(short_path, client):
    box = Box(short_path)
    foreign = _install_042(box, client)
    install(client, home=box.home, env=box.env)
    _init(box, client)
    first = box.config(client).read_bytes()

    install(client, home=box.home, env=box.env)

    assert box.config(client).read_bytes() == first
    uninstall(client, home=box.home, env=box.env)
    assert box.read(client) == foreign
    assert not list((box.fsr / "hooks").iterdir())
    assert not list((box.home / ".claude").glob("agents/fsr-*"))


@pytest.mark.parametrize("upgraded,kept", [("claude", "codex"), ("codex", "claude")])
def test_upgrading_one_client_leaves_the_other_042_install_working(short_path, upgraded, kept):
    box = Box(short_path)
    for client in CLIENTS:
        _install_042(box, client) if client == "claude" else _second_client(box, client)
    before = box.config(kept).read_bytes()

    install(upgraded, home=box.home, env=box.env)

    assert box.config(kept).read_bytes() == before
    assert OLD_BODY in _hook(box, kept, FSR_LEARNING_MODE="off", FSR_INTENT_MODE="off")
    uninstall(upgraded, home=box.home, env=box.env)
    assert box.hook.is_file()
    assert OLD_BODY in _hook(box, kept, FSR_LEARNING_MODE="off", FSR_INTENT_MODE="off")


def _second_client(box: Box, client: str) -> None:
    """Add a 0.4.2 Codex install next to the Claude one: the hook file is the same."""
    _skill(box.home, client, "alpha-deploy", OLD_BODY)
    entry = json.loads((FIXTURE / "codex.json").read_text(encoding="utf-8"))
    hook = entry["hooks"]["UserPromptSubmit"][0]["hooks"][0]
    hook["command"] = hook["command"].replace("@HOOK@", str(box.hook))
    box.write(client, entry)
    _legacy_index(box, client)


@pytest.mark.parametrize("client", CLIENTS)
def test_spaces_and_unicode_in_every_path(short_path, client):
    box = Box(short_path, "Zoë 数据 con spazi")
    project = short_path / "progetto è più mio"
    _install_042(box, client)
    _skill(project, client, "beta-progetto", "PROJECT-BODY-è")

    install(client, home=box.home, env=box.env)
    assert OLD_BODY in _hook(box, client)
    _init(box, client, project=project)

    named = f"review the beta progetto: {PROMPT}"
    context = _hook(box, client, cwd=project, prompt=named)
    assert "beta-progetto" in context and "alpha-deploy" in context
    assert "PROJECT-BODY-è" in context
    old = _hook(box, client, script=FIXTURE / MARKER, cwd=project, prompt=named)
    assert "PROJECT-BODY-è" in old
    uninstall(client, home=box.home, env=box.env)
    assert not box.hook.exists()


def _two_projects(root: Path, box: Box, client: str) -> tuple[Path, Path]:
    projects = root / "a", root / "b"
    for project, name in zip(projects, ("only-in-a", "only-in-b"), strict=True):
        _skill(project, client, name, f"BODY-OF-{name}")
    _fillers(box, client)
    install(client, home=box.home, env=box.env)
    return projects


@pytest.mark.parametrize("client", CLIENTS)
def test_two_repositories_with_their_own_home_stay_apart(short_path, client):
    boxes = Box(short_path, "one"), Box(short_path, "two")
    first, _ = _two_projects(short_path, boxes[0], client)
    _, second = _two_projects(short_path, boxes[1], client)
    _init(boxes[0], client, project=first)
    _init(boxes[1], client, project=second)

    one = _hook(boxes[0], client, cwd=first)
    two = _hook(boxes[1], client, cwd=second)

    assert "only-in-a" in one and "only-in-b" not in one
    assert "only-in-b" in two and "only-in-a" not in two


@pytest.mark.parametrize("client", CLIENTS)
def test_shared_home_serves_the_last_indexed_project_known_limit(short_path, client):
    """OPEN, also in 0.4.2: one base index per client, and the hook does not look at ``cwd``.

    This pins the current behaviour so that the release report cannot claim isolation.
    """
    box = Box(short_path)
    first, second = _two_projects(short_path, box, client)
    _init(box, client, project=first)

    assert "BODY-OF-only-in-a" in _hook(box, client, cwd=second), "A leaks into B until rebuilt"

    _init(box, client, project=second)
    context = _hook(box, client, cwd=second)
    assert "only-in-b" in context and "only-in-a" not in context


def _old_case(box: Box) -> Path:
    """A case collected by 0.4.2: old date, no retention mark."""
    database = box.fsr / "learning" / "reviews.sqlite3"
    database.parent.mkdir(parents=True)
    dossier = {
        "at": "2020-01-01T00:00:00.000Z",
        "prompt": "OLD-PROMPT",
        "candidates": [{"name": "alpha-deploy", "kind": "skill", "id": "alpha-deploy"}],
    }
    with closing(sqlite3.connect(database)) as db:
        db.executescript((FIXTURE / "learning.sql").read_text(encoding="utf-8"))
        with db:
            db.execute(
                "INSERT INTO cases VALUES('old','s0','collect','reviewed',?,NULL,NULL,?,'user')",
                (json.dumps(dossier), json.dumps({"decision": "inject"})),
            )
    return database


def _ids(database: Path) -> list[str]:
    with closing(sqlite3.connect(database)) as db:
        return [row[0] for row in db.execute("SELECT id FROM cases ORDER BY rowid")]


def test_learning_data_survives_upgrade_use_and_uninstall(short_path):
    box = Box(short_path)
    _install_042(box, "claude")
    database = _old_case(box)
    original = database.read_bytes()

    install("claude", home=box.home, env=box.env)
    _init(box, "claude")
    _hook(box, "claude")

    assert database.read_bytes() == original, "collection is off unless chosen"
    assert "alpha-deploy" in _hook(box, "claude", FSR_LEARNING_MODE="collect")
    assert _ids(database)[0] == "old" and len(_ids(database)) == 2
    assert learning_control.export(box.env)["totals"]["judged"] == 1
    uninstall("claude", home=box.home, env=box.env)
    install("claude", home=box.home, env=box.env)
    assert _ids(database)[0] == "old"
