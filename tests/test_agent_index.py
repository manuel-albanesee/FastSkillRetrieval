import json
import os
import sqlite3
from pathlib import Path

from fastskillretrieval import coding_taxonomy
from fastskillretrieval.agent_index import collect, focus, index_dir, init_index, signature
from fastskillretrieval.coding_taxonomy import VOCABULARY_DIGEST
from fastskillretrieval.install_agent import LISTING_MOD, MARKER, PLUGIN_DIRS, install, uninstall

SKILL = "---\nname: {name}\ndescription: {text}\n---\n\n# {name}\n\nUse this to {text}.\n"
AGENT = (
    "---\nname: reviewer\ndescription: review TypeScript diffs for regressions\n---\n"
    "Review the diff carefully.\n"
)
COMMAND = "---\ndescription: deploy the service to production safely\n---\nDeploy now.\n"


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _claude_home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    plugin = tmp_path / "plugins" / "demo"
    _write(
        home / ".claude" / "plugins" / "installed_plugins.json",
        json.dumps({"plugins": {"demo@market": [{"installPath": str(plugin)}]}}),
    )
    _write(
        plugin / "skills" / "gradle-helper" / "SKILL.md",
        SKILL.format(name="gradle-helper", text="fix Gradle build failures in Java projects"),
    )
    _write(plugin / "agents" / "reviewer.md", AGENT)
    _write(plugin / "commands" / "deploy.md", COMMAND)
    _write(
        home / ".claude" / "skills" / "sql-tuner" / "SKILL.md",
        SKILL.format(name="sql-tuner", text="optimise slow PostgreSQL queries and indexes"),
    )
    return home


def test_collect_finds_skills_agents_commands_and_plugin_origin(tmp_path):
    found = collect("claude", _claude_home(tmp_path))
    names = {(s.kind, s.display) for s in found}
    assert ("skill", "sql-tuner") in names
    assert ("skill", "demo:gradle-helper") in names
    assert ("agent", "demo:reviewer") in names
    assert ("command", "demo:deploy") in names


def test_disabled_plugin_is_skipped(tmp_path):
    home = _claude_home(tmp_path)
    _write(
        home / ".claude" / "settings.json",
        json.dumps({"enabledPlugins": {"demo@market": False}}),
    )
    assert {s.display for s in collect("claude", home)} == {"sql-tuner"}


def _skills_dir_plugin(root: Path, *, default_enabled: bool = True) -> None:
    _write(
        root / ".claude-plugin" / "plugin.json",
        json.dumps({"name": "ecc", "defaultEnabled": default_enabled}),
    )
    _write(
        root / "skills" / "gradle-helper" / "SKILL.md",
        SKILL.format(name="gradle-helper", text="fix Gradle build failures in Java projects"),
    )
    _write(root / "agents" / "reviewer.md", AGENT)
    _write(root / "commands" / "deploy.md", COMMAND)


def test_init_index_discovers_caronte_ecc_with_empty_registry(short_path):
    home = short_path / "home"
    project = short_path / "project"
    registry = home / ".claude" / "plugins" / "installed_plugins.json"
    _write(registry, '{"plugins": {}}')
    _write(
        home / ".claude" / "skills" / "sql-tuner" / "SKILL.md",
        SKILL.format(name="sql-tuner", text="optimise slow PostgreSQL queries and indexes"),
    )
    env = {"FSR_HOME": str(project / ".caronte" / ".fsr")}
    before = init_index("claude", home=home, project=project, env=env, if_stale=True)
    assert before["published"] == 1

    _skills_dir_plugin(project / ".claude" / "skills" / "ecc", default_enabled=False)
    _write(project / ".claude" / "settings.local.json", '{"enabledPlugins":{"ecc@skills-dir":true}}')
    after = init_index("claude", home=home, project=project, env=env, if_stale=True)
    assert after["rebuilt"] and after["published"] == 4
    mapping = json.loads((index_dir("claude", env) / "sources.json").read_text("utf-8"))
    assert {item["name"] for item in mapping.values()} == {
        "sql-tuner", "ecc:gradle-helper", "ecc:reviewer", "ecc:deploy",
    }
    assert {item.display for item in collect("claude", home, short_path / "other")} == {"sql-tuner"}
    assert registry.read_text("utf-8") == '{"plugins": {}}'

    _write(project / ".claude" / "settings.local.json", '{"enabledPlugins":{"ecc@skills-dir":false}}')
    disabled = init_index("claude", home=home, project=project, env=env, if_stale=True)
    assert disabled["rebuilt"] and disabled["published"] == 1


def test_claude_prefers_user_skills_dir_plugin_then_installed_plugin(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    local, user, marketplace = (
        project / ".claude" / "skills" / "ecc",
        home / ".claude" / "skills" / "ecc-copy",
        tmp_path / "marketplace",
    )
    for root in (local, user, marketplace):
        _skills_dir_plugin(root)

    def plugin_items():
        items = [item for item in collect("claude", home, project) if item.origin == "plugin:ecc"]
        assert len(items) == 3
        return items

    assert all(item.path.is_relative_to(user) for item in plugin_items())
    _write(home / ".claude" / "plugins" / "installed_plugins.json", json.dumps({
        "plugins": {"ecc@market": [{"installPath": str(marketplace), "scope": "user"}]},
    }))
    assert all(item.path.is_relative_to(marketplace) for item in plugin_items())


def test_claude_keeps_registered_plugin_scopes_and_ignores_stale_skills_dir_entry(tmp_path):
    home, project, other = (tmp_path / name for name in ("home", "project", "other"))
    local = project / ".claude" / "skills" / "ecc"
    marketplace = tmp_path / "marketplace"
    for root in (local, marketplace):
        _skills_dir_plugin(root)
    _write(home / ".claude" / "plugins" / "installed_plugins.json", json.dumps({
        "plugins": {
            "ecc@skills-dir": [{"installPath": str(local), "scope": "user"}],
            "ecc@market": [{"installPath": str(marketplace), "scope": "local",
                            "projectPath": str(project)}],
        },
    }))
    assert collect("claude", home, other) == []
    found = collect("claude", home, project)
    assert len(found) == 3
    assert all(item.path.is_relative_to(marketplace) for item in found)


def test_init_index_builds_searchable_registry(tmp_path):
    home = _claude_home(tmp_path)
    env = {"FSR_HOME": str(tmp_path / "fsr")}
    summary = init_index("claude", home=home, env=env)
    assert summary["status"] == "ok"
    assert summary["found"] == {"skill": 2, "agent": 1, "command": 1}
    assert summary["published"] == 4 and summary["skipped_count"] == 0
    with sqlite3.connect(index_dir("claude", env) / "registry.sqlite3") as db:
        row = db.execute(
            "SELECT c.name FROM capability_fts f JOIN capabilities c ON c.id = f.capability_id "
            "WHERE capability_fts MATCH ? ORDER BY bm25(capability_fts) LIMIT 1",
            ('"gradle"',),
        ).fetchone()
        assert db.execute("SELECT digest FROM fsr_coding_vocabulary").fetchone() == (
            VOCABULARY_DIGEST,
        )
        assert set(db.execute("SELECT facet, concept, evidence FROM fsr_coding_facets "
                              "WHERE name='agent--reviewer'")) == {
            ("technology", "typescript", "description"), ("activity", "review", "name")
        }
    assert row == ("gradle-helper",)
    mapping = json.loads((index_dir("claude", env) / "sources.json").read_text("utf-8"))
    assert mapping["agent--reviewer"]["name"] == "demo:reviewer"
    with sqlite3.connect(index_dir("claude", env) / "registry.sqlite3") as db:
        _assert_types_match(db, mapping)


def _assert_types_match(db, mapping):
    rows = db.execute("SELECT name, display, kind, origin FROM fsr_resource_types").fetchall()
    assert {name: {"kind": kind, "name": display, "origin": origin}
            for name, display, kind, origin in rows} == mapping
    assert {kind for _, _, kind, _ in rows} >= {"skill", "command"}


def test_codex_index_has_the_resource_types(tmp_path):
    home = tmp_path / "home"
    _write(home / ".codex" / "skills" / "helper" / "SKILL.md",
           "---\nname: helper\ndescription: Helps with the Gradle build of a Java project.\n---\n")
    _write(home / ".codex" / "prompts" / "ship.md",
           "---\ndescription: Ship the current branch after running every release check.\n---\n")
    env = {"FSR_HOME": str(tmp_path / "fsr")}
    init_index("codex", home=home, env=env)
    mapping = json.loads((index_dir("codex", env) / "sources.json").read_text("utf-8"))
    with sqlite3.connect(index_dir("codex", env) / "registry.sqlite3") as db:
        _assert_types_match(db, mapping)


def test_signature_follows_the_resource_types_version(monkeypatch):
    before = signature([])
    monkeypatch.setattr(coding_taxonomy, "RESOURCE_TYPES_VERSION", 999)
    assert signature([]) != before


def test_focus_reads_the_name():
    assert focus("agent--typescript-reviewer") == "typescript reviewer (review reviewe)"
    assert focus("cmd--go-build") == "go build"
    assert focus("agent--java-build-resolver--plugin-ecc") == "java build resolver (resolv resolve)"


def test_index_prefixes_descriptions_with_the_name(tmp_path):
    # Ranking on a real index is measured by scripts/hook_eval.cjs; here: the name words are indexed
    # at the head of the weighted columns, so a name-matching definition gains on "review typescript".
    home = tmp_path / "home"
    plugin = tmp_path / "plugins" / "demo"
    _write(
        home / ".claude" / "plugins" / "installed_plugins.json",
        json.dumps({"plugins": {"demo@market": [{"installPath": str(plugin)}]}}),
    )
    _write(
        plugin / "agents" / "typescript-reviewer.md",
        "---\nname: typescript-reviewer\ndescription: Expert code reviewer for type safety, "
        "async correctness and idiomatic patterns in diffs\n---\nReview.\n",
    )
    env = {"FSR_HOME": str(tmp_path / "fsr")}
    init_index("claude", home=home, env=env)
    with sqlite3.connect(index_dir("claude", env) / "registry.sqlite3") as db:
        row = db.execute(
            "SELECT f.description, f.use_when FROM capability_fts f JOIN capabilities c "
            "ON c.id = f.capability_id WHERE c.name = 'agent--typescript-reviewer'"
        ).fetchone()
    assert all(column.startswith("typescript reviewer review reviewe expert") for column in row)


def test_if_stale_skips_unchanged_and_rebuilds_on_change(tmp_path):
    home = _claude_home(tmp_path)
    env = {"FSR_HOME": str(tmp_path / "fsr")}
    first = init_index("claude", home=home, env=env, if_stale=True)
    assert first["rebuilt"] is True and first["status"] == "ok"
    again = init_index("claude", home=home, env=env, if_stale=True)
    assert again["status"] == "current" and again["rebuilt"] is False
    _write(
        home / ".claude" / "skills" / "new-one" / "SKILL.md",
        SKILL.format(name="new-one", text="draft release notes from commits"),
    )
    third = init_index("claude", home=home, env=env, if_stale=True)
    assert third["rebuilt"] is True and third["published"] == 5


def test_install_is_idempotent_and_uninstall_keeps_foreign_entries(tmp_path):
    home = tmp_path / "home"
    env = {"FSR_HOME": str(tmp_path / "fsr")}
    settings = home / ".claude" / "settings.json"
    foreign = {"hooks": [{"type": "command", "command": "echo other"}]}
    _write(settings, json.dumps({"model": "x", "hooks": {"UserPromptSubmit": [foreign]}}))

    install("claude", home=home, env=env)
    install("claude", home=home, env=env)
    config = json.loads(settings.read_text("utf-8"))
    entries = config["hooks"]["UserPromptSubmit"]
    assert config["model"] == "x" and foreign in entries
    assert sum(MARKER in json.dumps(e) for e in entries) == 1
    assert sum(MARKER in json.dumps(e) for e in config["hooks"]["SessionStart"]) == 1  # user-facing banner
    assert (home / ".claude" / "commands" / "fsr-init-index.md").is_file()
    assert (tmp_path / "fsr" / "hooks" / MARKER).is_file()
    assets = ("fsr-distillation.cjs", "fsr-intent.cjs", "fsr-intent-model.json",
              "fsr-coding-taxonomy.cjs", "fsr-coding-vocabulary.json")
    for asset in assets:
        assert (tmp_path / "fsr" / "hooks" / asset).is_file()

    uninstall("claude", home=home, env=env)
    after = json.loads(settings.read_text("utf-8"))
    assert after["hooks"]["UserPromptSubmit"] == [foreign]
    assert "SessionStart" not in after["hooks"]
    assert not (home / ".claude" / "commands" / "fsr-init-index.md").exists()
    for asset in assets:
        assert not (tmp_path / "fsr" / "hooks" / asset).exists()


def test_install_enables_agent_listing_mod_and_uninstall_removes_it(tmp_path):
    home = tmp_path / "home"
    env = {"FSR_HOME": str(tmp_path / "fsr")}
    settings = home / ".claude" / "settings.json"
    other = str(tmp_path / "other-mod")
    _write(settings, json.dumps({"env": {"KEEP_ME": "1", PLUGIN_DIRS: other}}))
    mod = tmp_path / "fsr" / "mods" / LISTING_MOD

    install("claude", home=home, env=env)
    (mod / "config.json").write_text('{"mode": "names"}', encoding="utf-8")
    install("claude", home=home, env=env)
    block = json.loads(settings.read_text("utf-8"))["env"]
    assert block["KEEP_ME"] == "1"
    assert block[PLUGIN_DIRS].split(os.pathsep) == [other, str(mod)]
    assert (mod / "hooks" / "register.ts").is_file() and (mod / ".claude-plugin" / "plugin.json").is_file()
    assert not (mod / "hooks" / "register.test.ts").exists()
    assert (mod / "config.json").read_text(encoding="utf-8") == '{"mode": "names"}'  # user settings survive

    uninstall("claude", home=home, env=env)
    assert json.loads(settings.read_text("utf-8"))["env"] == {"KEEP_ME": "1", PLUGIN_DIRS: other}
    assert not mod.exists()


def test_install_without_agent_listing_and_codex_leave_env_alone(tmp_path):
    home = tmp_path / "home"
    env = {"FSR_HOME": str(tmp_path / "fsr")}
    install("claude", home=home, env=env)
    install("claude", home=home, env=env, agent_listing=False)
    assert "env" not in json.loads((home / ".claude" / "settings.json").read_text("utf-8"))
    install("codex", home=home, env=env)
    assert "env" not in json.loads((home / ".codex" / "hooks.json").read_text("utf-8"))
