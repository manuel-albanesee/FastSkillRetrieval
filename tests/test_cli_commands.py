"""Each operator command of the agent CLI reaches its function and keeps its exit code."""

import json
from pathlib import Path

import pytest

from fastskillretrieval import agent_index, agent_review, cli, hide_agents, hide_skills


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    for variable in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(variable, str(tmp_path))
    monkeypatch.setenv("FSR_HOME", str(tmp_path / "fsr"))
    monkeypatch.chdir(tmp_path)
    assert Path.home() == tmp_path
    return tmp_path


def run(capsys, *argv) -> tuple[int, dict]:
    code = cli.main(list(argv))
    return code, json.loads(capsys.readouterr().out)


def usage_error(capsys, *argv) -> str:
    with pytest.raises(SystemExit) as stopped:
        cli.main(list(argv))
    assert stopped.value.code == 2
    return capsys.readouterr().err


def test_every_agent_command_of_the_parser_has_a_function():
    commands = cli.agent_parser()._subparsers._group_actions[0].choices
    assert set(cli.AGENT_COMMANDS) == set(commands)


def test_install_without_index_then_uninstall(home, capsys):
    code, installed = run(capsys, "install", "--no-index")
    assert (code, installed["status"]) == (0, "ok")
    assert "index" not in installed and "next" in installed
    code, removed = run(capsys, "uninstall")
    assert (code, removed) == (0, {"status": "ok", "agent": "claude", "hook_removed": True})


def test_install_builds_the_index_and_drops_the_next_step(home, capsys, monkeypatch):
    seen = {}

    def build(agent, **options):
        seen.update(options, agent=agent)
        options["log"]("indexing")
        return {"status": "ok", "published": 0, "found": {}, "skipped": [], "seconds": 0}

    monkeypatch.setattr(agent_index, "init_index", build)
    code = cli.main(["install", "--agent", "codex"])
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert code == 0 and "next" not in result and result["index"]["status"] == "ok"
    assert (seen["agent"], seen["project"], seen["if_stale"]) == ("codex", home, True)
    assert "  indexing\n" in output.err


def test_install_succeeds_when_indexing_fails(capsys, monkeypatch):
    def fail(*_, **__):
        raise RuntimeError("no registry")

    monkeypatch.setattr(agent_index, "init_index", fail)
    code = cli.main(["install"])
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert code == 0 and result["index"] == {"status": "error", "error": "no registry"}
    assert "next" in result and "Indexing failed: no registry" in output.err


def test_review_agents_lists_summarises_and_applies(capsys, monkeypatch):
    code, listed = run(capsys, "review-agents", "list", "--agent", "codex")
    assert (code, listed) == (0, {"status": "ok", "agent": "codex", "agents": []})
    code, status = run(capsys, "review-agents", "status")
    assert (code, status["total"]) == (0, 0)
    code, shown = run(capsys, "review-agents", "show", "agent--absent")
    assert (code, shown["reason"]) == (0, "unknown_agent_folder")
    calls = []
    monkeypatch.setattr(
        agent_review, "apply", lambda *args, **kw: calls.append((args, kw)) or {"status": "ok"}
    )
    run(capsys, "review-agents", "apply", "agent--x", "--label", "X",
        "--description-vs-prompt", "4")
    assert calls == [(("claude", "agent--x", "", "X", 4, None), {"keywords": None})]


@pytest.mark.parametrize("action", ["show", "apply"])
def test_review_agents_needs_a_folder(capsys, action):
    assert f"review-agents {action} requires the agent folder" in usage_error(
        capsys, "review-agents", action
    )


def test_hide_skills_and_restore(capsys, monkeypatch):
    monkeypatch.setattr(hide_skills, "hide", lambda: {"status": "ok", "did": "hide"})
    monkeypatch.setattr(hide_skills, "restore", lambda: {"status": "ok", "did": "restore"})
    assert run(capsys, "hide-skills") == (0, {"status": "ok", "did": "hide"})
    assert run(capsys, "hide-skills", "--restore") == (0, {"status": "ok", "did": "restore"})


def test_hide_agents_needs_a_plugin_unless_restoring(capsys, monkeypatch):
    assert "hide-agents requires --plugin unless --restore" in usage_error(capsys, "hide-agents")
    calls = []
    monkeypatch.setattr(
        hide_agents, "hide", lambda *args, **kw: calls.append((args, kw)) or {"status": "ok"}
    )
    monkeypatch.setattr(hide_agents, "restore", lambda path: {"status": "ok", "path": str(path)})
    run(capsys, "hide-agents", "--plugin", "p", "--keep", "p:a", "--dry-run")
    assert calls == [((["p"], None), {"keep": ["p:a"], "dry_run": True})]
    assert run(capsys, "hide-agents", "--restore", "--settings", "s.json")[1]["path"] == "s.json"


def test_init_index_refuses_distilled_options_that_do_not_fit(capsys):
    assert "--distilled requires --agent claude" in usage_error(
        capsys, "init-index", "--agent", "codex", "--distilled"
    )
    assert "--compound-model requires --distilled" in usage_error(
        capsys, "init-index", "--compound-model", "model"
    )
