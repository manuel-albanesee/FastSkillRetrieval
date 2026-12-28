"""What only project A can see never reaches a prompt that comes from another directory.

One shared FSR_HOME, indexed from project A. Every resource of A carries a sentinel in its name,
description and text; the hook runs under node, as installed.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import venv
from contextlib import closing
from pathlib import Path

import numpy as np
import pytest

from fastskillretrieval.agent_index import init_index
from fastskillretrieval.compound import Router

HOOK = Path(__file__).parents[1] / "src" / "fastskillretrieval" / "assets" / "fsr-hook.cjs"
SENTINEL = "qzxsent"
TASK = "Deploy the alpha kubernetes ingress manifest to the staging cluster"
PROMPT = f"please {TASK.lower()}"
PROMPTS = (
    PROMPT,
    f"use an agent to {TASK.lower()}",
    "use the kubernetes skill to deploy the alpha ingress manifest and ask the agent to "
    "review the kubernetes staging cluster",
    "find the command that deploys the alpha kubernetes ingress manifest",
)
MODES = (
    {},
    {"FSR_CODING_TAXONOMY": "0"},
    {"FSR_CODING_TAXONOMY": "all"},
    {"FSR_DIRECTORY_MODE": "apply", "FSR_DIRECTORY_EXTEND": "1"},
    {"FSR_TYPE_MODE": "off", "FSR_CLAUSE_MODE": "off"},
    {"FSR_MODE": "suggest"},
)

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is required")


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _definition(path: Path, name: str, description: str = TASK, body: str = "") -> None:
    _write(path, f"---\nname: {name}\ndescription: {description}.\n---\n{body or name}\n")


def _resources(base: Path, client: str) -> None:
    """The project's own resources of each type ``client`` collects."""
    mine = f"{SENTINEL} {TASK}"
    for folder in (".claude",) if client == "claude" else (".agents", ".codex"):
        for number in range(3):
            name = f"{SENTINEL}-skill{folder[1:]}{number}"
            _definition(base / folder / "skills" / name / "SKILL.md", name, mine, f"BODY {name}")
    if client == "claude":
        for kind in ("agents", "commands"):
            name = f"{SENTINEL}-kubernetes-{kind[:-1]}"
            _definition(base / ".claude" / kind / f"{name}.md", name, mine, f"BODY {name}")


def _plugin(folder: Path, name: str) -> None:
    skill = f"{name}-kubernetes"
    _definition(folder / "skills" / skill / "SKILL.md", skill, f"{name} {TASK}", f"BODY {name}")
    _definition(folder / "agents" / f"{name}-agent.md", f"{name}-agent", f"{name} {TASK}")


class Box:
    def __init__(self, root: Path, client: str):
        self.client = client
        self.home, self.fsr = root / "home", root / "fsr"
        self.a, self.b = root / "work" / "proj", root / "work" / "proj2"
        (self.a / "sub" / "deep").mkdir(parents=True)
        self.b.mkdir(parents=True)
        self.env = {"FSR_HOME": str(self.fsr)}
        self.sessions = 0
        base = self.home / f".{client}" / "skills"
        _definition(base / "alpha-deploy" / "SKILL.md", "alpha-deploy", body="USER-BODY")
        for number in range(25):
            _definition(
                base / f"filler-{number}" / "SKILL.md", f"filler-{number}",
                f"Unrelated archival topic number {number} about pottery glazing",
            )
        _resources(self.a, client)
        if client == "claude":
            self._plugins(root)

    def _plugins(self, root: Path) -> None:
        """One plugin installed for A only, one installed by the user that only A enables."""
        local, enabled = root / "plugins" / "local", root / "plugins" / "enabled"
        _plugin(local, f"{SENTINEL}local")
        _plugin(enabled, f"{SENTINEL}enabled")
        installed = {
            f"{SENTINEL}local@m": [
                {"scope": "project", "projectPath": str(self.a), "installPath": str(local)}],
            f"{SENTINEL}enabled@m": [{"scope": "user", "installPath": str(enabled)}],
        }
        _write(self.home / ".claude" / "plugins" / "installed_plugins.json",
               json.dumps({"plugins": installed}))
        _write(self.home / ".claude" / "settings.json",
               json.dumps({"enabledPlugins": {f"{SENTINEL}enabled@m": False}}))
        _write(self.a / ".claude" / "settings.json",
               json.dumps({"enabledPlugins": {f"{SENTINEL}enabled@m": True}}))

    def init(self, project: Path | None = None, **options) -> dict:
        result = init_index(self.client, home=self.home, env=self.env,
                            project=project or self.a, **options)
        assert result["status"] in ("ok", "current"), result
        return result

    def environ(self, **extra: str) -> dict:
        env = {key: value for key, value in os.environ.items() if not key.startswith("FSR_")}
        return {**env, **self.env, **extra}

    def emit(self, event: dict, **extra: str) -> str:
        """Everything the hook prints for one event."""
        process = subprocess.run(
            ["node", str(HOOK), self.client], input=json.dumps(event), text=True, encoding="utf-8",
            capture_output=True, env=self.environ(**extra), check=True,
        )
        return process.stdout

    def ask(self, cwd, prompt: str = PROMPT, **extra: str) -> str:
        self.sessions += 1
        event = {"prompt": prompt, "session_id": f"s{self.sessions}"}
        if cwd is not None:
            event["cwd"] = str(cwd)
        return self.emit(event, **extra)

    def node(self, script: str) -> str:
        process = subprocess.run(
            ["node", "-e", f"const h=require({json.dumps(str(HOOK))});{script}"], text=True,
            encoding="utf-8", capture_output=True, env=self.environ(), check=True,
        )
        return process.stdout


@pytest.fixture(params=("claude", "codex"))
def box(request, short_path):
    value = Box(short_path, request.param)
    value.init()
    return value


def test_another_project_gets_no_trace_of_the_indexed_one(box):
    for prompt in PROMPTS:
        for mode in MODES:
            out = box.ask(box.b, prompt, **mode)
            assert SENTINEL not in out.lower(), (prompt, mode)
    # The hidden resources take no slot away from the lawful one.
    assert "USER-BODY" in box.ask(box.b)


def test_the_project_and_its_folders_see_their_resources(box, short_path):
    places = [box.a, box.a / "sub" / "deep", box.a / "sub" / ".."]
    if os.name != "nt":
        (short_path / "link").symlink_to(box.a, target_is_directory=True)
        places.append(short_path / "link" / "sub")
    for cwd in places:
        assert f"BODY {SENTINEL}" in box.ask(cwd), cwd


def test_an_unknown_directory_counts_as_outside(box, short_path):
    for cwd in (None, "", "relative", short_path / "absent", box.a.parent, 7):
        out = box.ask(cwd)
        assert "alpha-deploy" in out and SENTINEL not in out, cwd


def test_banner_and_diagnostics_count_only_what_the_directory_sees(box):
    def banner(cwd):
        return box.emit({"hook_event_name": "SessionStart", "cwd": str(cwd)})

    assert "26 skills · 0 agents · 0 commands" in banner(box.b)
    assert "26 skills" not in banner(box.a)

    def diagnose(cwd):
        event = json.dumps({"prompt": PROMPT, "cwd": str(cwd)})
        return box.node(f"console.log(JSON.stringify(h.diagnose({event},'{box.client}')))")

    assert "alpha-deploy" in diagnose(box.b) and SENTINEL not in diagnose(box.b)
    assert SENTINEL in diagnose(box.a)


def test_the_index_records_the_real_project_and_an_older_index_is_unchanged(box):
    database = box.fsr / "index" / box.client / "registry.sqlite3"
    sources = json.loads(database.with_name("sources.json").read_text(encoding="utf-8"))
    with closing(sqlite3.connect(database)) as db:
        rows = db.execute("SELECT name, root FROM fsr_project_scope").fetchall()
    assert {root for _, root in rows} == {os.path.realpath(box.a)}
    assert {name for name, _ in rows} == {name for name in sources if SENTINEL in name}
    assert all(sources[name]["project_only"] for name, _ in rows)

    # An index built before the marker existed behaves as before until it is rebuilt.
    pointer = json.loads((box.fsr / "g" / box.client / "current.json").read_text(encoding="utf-8"))
    active = box.fsr / "g" / box.client / pointer["generation"] / "index" / box.client
    with closing(sqlite3.connect(active / "registry.sqlite3")) as db:
        db.execute("DROP TABLE fsr_project_scope")
    assert SENTINEL in box.ask(box.b)


def test_indexing_another_project_replaces_the_first(box):
    name = "alpha-kubernetes-ingress"
    folder = ".claude" if box.client == "claude" else ".agents"
    _definition(box.b / folder / "skills" / name / "SKILL.md", name, body="BODY-B")

    assert name not in box.ask(box.b), "B's own resources appear only after init-index in B"
    box.init(box.b, if_stale=True)

    assert "BODY-B" in box.ask(box.b) and name not in box.ask(box.a)
    assert SENTINEL not in box.ask(box.a)


def test_if_stale_rebuilds_for_a_copy_of_the_project(box):
    """Same names, sizes and dates in another directory: only the root tells them apart."""
    copy = box.a.parent / "copy"
    shutil.copytree(box.a, copy)
    if box.client == "claude":
        installed = box.home / ".claude" / "plugins" / "installed_plugins.json"
        value = json.loads(installed.read_text(encoding="utf-8"))
        value["plugins"][f"{SENTINEL}local@m"][0]["projectPath"] = str(copy)
        _write(installed, json.dumps(value))

    assert box.init(copy, if_stale=True)["rebuilt"]
    assert not box.init(copy, if_stale=True)["rebuilt"]
    assert SENTINEL in box.ask(copy) and SENTINEL not in box.ask(box.a)


def test_a_plugin_disabled_by_the_project_marks_nothing_of_the_user(short_path):
    box = Box(short_path, "claude")
    _write(box.home / ".claude" / "settings.json",
           json.dumps({"enabledPlugins": {f"{SENTINEL}enabled@m": True}}))
    _write(box.a / ".claude" / "settings.json",
           json.dumps({"enabledPlugins": {f"{SENTINEL}enabled@m": False}}))
    box.init()

    for cwd in (box.a, box.b):
        assert f"{SENTINEL}enabled" not in box.ask(cwd, FSR_BODY_HITS="9")
    assert "alpha-deploy" in box.ask(box.b)


def test_learning_keeps_project_resources_out_of_another_project(short_path):
    box = Box(short_path, "claude")
    box.init()
    database = box.fsr / "learning" / "reviews.sqlite3"
    for prompt in PROMPTS:
        out = box.ask(box.b, prompt, FSR_LEARNING_MODE="collect", FSR_CANDIDATE_MODE="shadow")
        assert SENTINEL not in out
    assert SENTINEL.encode() not in database.read_bytes()

    # Distillation reads the whole catalogue: from B it must see B's view of it.
    common = {"session_id": "learn", "cwd": str(box.b)}
    box.emit({**common, "prompt": "/fsr-learn-auto"}, FSR_LEARNING_MODE="collect")
    seen = []
    for batch in range(6):
        agent = {**common, "agent_id": f"r{batch}", "agent_type": "fsr-learning-routine"}
        out = box.emit({**agent, "hook_event_name": "SubagentStart"}, FSR_LEARNING_MODE="collect")
        assert SENTINEL not in out
        text = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        payload = json.loads(text[text.index("{"):])
        if not payload.get("sources"):
            break
        seen += [item["id"] for item in payload["sources"]]
        report = {"stage": "distill", "batch_id": payload["batch_id"], "cards": [
            {"id": item["id"], "source_sha256": item["source_sha256"], "summary": "s",
             "use_when": ["u"], "avoid_when": [], "prerequisites": [], "keywords": [],
             "examples_it": ["i"], "examples_en": ["e"]} for item in payload["sources"]]}
        box.emit({**agent, "hook_event_name": "SubagentStop",
                  "last_assistant_message": json.dumps(report)}, FSR_LEARNING_MODE="collect")
        if len(seen) == 26:
            break
    assert "alpha-deploy" in seen and len(seen) == 26
    assert not [f for f in (box.b / ".fsr").rglob("*") if SENTINEL in f.name]


def test_optional_compound_route_drops_excluded_names_before_its_limits():
    router = Router.__new__(Router)
    router.db = sqlite3.connect(":memory:")
    router.db.execute("CREATE VIRTUAL TABLE idx USING fts5(name UNINDEXED, kind UNINDEXED, "
                      "title, purpose, intent, tech, sections, aliases)")
    names = ["hidden", "lawful", "second"]
    for name in names:
        router.db.execute("INSERT INTO idx VALUES (?,'skill','deploy','','','','','')", (name,))
    router.names, router.cards = names, {name: ("skill", set(), set()) for name in names}
    clause = {"query": "deploy", "kind": "skill", "terms": ["deploy"], "exclude": ["hidden"],
              "coding_scope": {"terms": []}}

    for allowed in (None, set(names)):
        _, lex, dense = router._rank(clause, np.array([1.0, 0.2, 0.5]), allowed)
        assert [name for name, _ in lex] == ["lawful", "second"]
        assert dense == ["second", "lawful"], "best vector first"
    router.db.close()


def _fake_compound(root: Path, sent: Path, names: object = None) -> Path:
    """An interpreter whose compound module records its request, then answers ``names`` or fails.

    The hook starts FSR_COMPOUND_PYTHON without a shell and with ``-I -m``: a small virtual
    environment is a real executable on every system and imports the stand-in module.
    """
    venv.EnvBuilder(symlinks=os.name != "nt").create(root)
    version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    site = root / ("Lib" if os.name == "nt" else f"lib/{version}") / "site-packages"
    _write(site / "fastskillretrieval" / "__init__.py", "")
    _write(site / "fastskillretrieval" / "compound.py",
           "import pathlib, sys\n"
           f"pathlib.Path({str(sent)!r}).write_bytes(sys.stdin.buffer.read())\n"
           + ("sys.exit(1)\n" if names is None else f"print({json.dumps(names)!r})\n"))
    return root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def test_hook_tells_the_compound_route_what_to_leave_out(short_path):
    box = Box(short_path, "claude")
    box.init()
    index = box.fsr / "g" / "claude"
    active = index / json.loads((index / "current.json").read_text())["generation"]
    (active / "index" / "claude" / "compound.sqlite3").write_bytes(b"")
    sent = short_path / "sent.json"
    fake = _fake_compound(short_path / "fake", sent)
    excluded = {}
    for cwd in (box.a, box.b):
        sent.unlink(missing_ok=True)
        box.ask(cwd, PROMPTS[2], FSR_COMPOUND_PYTHON=str(fake))
        request = json.loads(sent.read_text(encoding="utf-8"))
        excluded[cwd] = [clause.get("exclude", []) for clause in request]

    assert excluded[box.a] == [[], []]
    assert excluded[box.b][0] == excluded[box.b][1]
    assert excluded[box.b][0] and all(SENTINEL in name for name in excluded[box.b][0])


@pytest.mark.parametrize("shape", [list, lambda names: {"names": names, "scoped": [False, False]}],
                         ids=["list", "object"])
def test_hook_delivers_what_the_compound_route_answers(short_path, shape):
    box = Box(short_path, "claude")
    box.init()
    index = box.fsr / "g" / "claude"
    active = index / json.loads((index / "current.json").read_text())["generation"]
    (active / "index" / "claude" / "compound.sqlite3").write_bytes(b"")
    # A skill that no word of the request matches: only the compound route can bring it in.
    answer = ["filler-7", f"agent--{SENTINEL}-kubernetes-agent"]
    fake = _fake_compound(short_path / "fake", short_path / "sent.json", shape(answer))
    out = box.ask(box.a, PROMPTS[2], FSR_COMPOUND_PYTHON=str(fake))
    context = json.loads(out)["hookSpecificOutput"]["additionalContext"]

    listed = context.split("(use only if they fit): ")[1].split("\n")[0]
    assert listed == f"filler-7 (skill), {SENTINEL}-kubernetes-agent (agent)"


def test_the_hook_never_creates_a_missing_registry(short_path):
    box = Box(short_path, "claude")
    registry = box.fsr / "index" / "claude" / "registry.sqlite3"
    registry.parent.mkdir(parents=True)

    assert box.ask(box.b) == ""
    assert not registry.exists()
