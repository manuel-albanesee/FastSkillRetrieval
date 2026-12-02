import json

import pytest

from fastskillretrieval import agent_review
from fastskillretrieval.agent_index import _candidate, init_index, signature, sources_dir
from fastskillretrieval.cli import main
from fastskillretrieval.install_agent import install

ORIGINAL = "Reviews TypeScript diffs and flags regressions in the type system when asked by the user"
GOOD = "Reviews TypeScript changes for type errors and regressions. Use when a diff touches typed code."


def _stage(env, folder="agent--ts-reviewer", description=ORIGINAL, body="Review the diff carefully."):
    target = sources_dir("claude", env) / folder
    target.mkdir(parents=True, exist_ok=True)
    (target / "SKILL.md").write_text(
        f"---\nname: {folder}\ndescription: {description}\n---\n{body}\n", encoding="utf-8"
    )


@pytest.fixture
def env(tmp_path):
    return {"FSR_HOME": str(tmp_path / "fsr")}


def _apply(env, **changes):
    values = {"description": GOOD, "label": "ts review", "description_vs_prompt": 2, "name_vs_description": 4}
    values.update(changes)
    return agent_review.apply("claude", "agent--ts-reviewer", env=env, **values)


def test_list_show_and_status_flow_pending_reviewed_stale(env):
    _stage(env)
    _stage(env, "perf-tuner")  # not an agent: never listed
    assert [r["status"] for r in agent_review.list_agents("claude", env)] == ["pending"]
    shown = agent_review.show("claude", "agent--ts-reviewer", env)
    assert shown["description"] == ORIGINAL and "Review the diff" in shown["prompt"]
    assert shown["limits"]["name_max"] == 40 and shown["limits"]["description_max"] == 300
    assert _apply(env)["status"] == "ok"
    assert agent_review.list_agents("claude", env)[0]["status"] == "reviewed"
    assert agent_review.summary("claude", env)["reviewed"] == 1
    _stage(env, body="Changed prompt.")
    assert agent_review.list_agents("claude", env)[0]["status"] == "stale"
    assert agent_review.summary("claude", env)["stale"] == 1
    assert agent_review.overrides("claude", env) == {}


def test_show_truncates_prompt_and_unknown_folder_is_rejected(env):
    _stage(env, body="x" * 9000)
    assert len(agent_review.show("claude", "agent--ts-reviewer", env)["prompt"]) == 6000
    assert agent_review.show("claude", "agent--missing", env)["status"] == "rejected"


@pytest.mark.parametrize("changes", [
    {"label": "x" * 41},
    {"description": "y" * 301},
    {"description": "too short"},
    {"description_vs_prompt": 0},
    {"name_vs_description": 6},
    {"description_vs_prompt": "3"},
])
def test_apply_rejects_values_out_of_limits(env, changes):
    _stage(env)
    assert _apply(env, **changes)["status"] == "rejected"
    assert agent_review.overrides("claude", env) == {} and agent_review.digest("claude", env) == ""


def test_apply_rejects_unknown_or_non_agent_folder(env):
    _stage(env, "perf-tuner")
    result = agent_review.apply("claude", "perf-tuner", GOOD, "x", 3, 3, env=env)
    assert result["status"] == "rejected"


def test_valid_override_changes_description_label_and_signature(env, tmp_path):
    _stage(env)
    root = sources_dir("claude", env)
    before = _candidate(root, {"name": "agent--ts-reviewer"})
    digest_before = agent_review.digest("claude", env)
    _apply(env)
    overrides = agent_review.overrides("claude", env)
    after = _candidate(root, {"name": "agent--ts-reviewer"}, overrides)
    assert after["description"].startswith("ts review") and GOOD in after["description"]
    assert after["description"] != before["description"]
    assert "ORIGINAL" not in after["description"] and ORIGINAL not in after["description"]
    assert signature([], agent_review.digest("claude", env)) != signature([], digest_before)


def test_if_stale_rebuilds_after_a_review(env, tmp_path):
    home = tmp_path / "home"
    agent = home / ".claude" / "agents" / "ts-reviewer.md"
    agent.parent.mkdir(parents=True)
    agent.write_text(f"---\nname: ts-reviewer\ndescription: {ORIGINAL}\n---\nReview the diff.\n", encoding="utf-8")
    assert init_index("claude", home=home, env=env, if_stale=True)["rebuilt"]
    assert not init_index("claude", home=home, env=env, if_stale=True)["rebuilt"]
    assert agent_review.list_agents("claude", env)[0]["status"] == "pending"
    assert _apply(env)["status"] == "ok"
    assert init_index("claude", home=home, env=env, if_stale=True)["rebuilt"]
    assert agent_review.list_agents("claude", env)[0]["status"] == "reviewed"  # survives the restage


def test_cli_end_to_end_with_temporary_home(env, monkeypatch, capsys):
    monkeypatch.setenv("FSR_HOME", env["FSR_HOME"])
    _stage(env)

    def run(*argv):
        assert main(["review-agents", *argv]) == 0
        return json.loads(capsys.readouterr().out)

    assert run("list")["agents"][0]["folder"] == "agent--ts-reviewer"
    assert run("show", "agent--ts-reviewer")["name"] == "ts-reviewer"
    rejected = run("apply", "agent--ts-reviewer", "--description", "short", "--label", "x",
                   "--description-vs-prompt", "3", "--name-vs-description", "3")
    assert rejected["status"] == "rejected"
    ok = run("apply", "agent--ts-reviewer", "--description", GOOD, "--label", "ts review",
             "--description-vs-prompt", "2", "--name-vs-description", "4")
    assert ok["status"] == "ok"
    assert run("status")["reviewed"] == 1


def test_keywords_are_normalized_and_saved(env):
    _stage(env)
    assert _apply(env, keywords=" Revisione Codice, revisione codice,,Tipi ")["status"] == "ok"
    entry = agent_review.overrides("claude", env)["agent--ts-reviewer"]
    assert entry["keywords"] == ["revisione codice", "tipi"]
    assert _apply(env, keywords=["A", "a", "b"])["status"] == "ok"
    assert agent_review.overrides("claude", env)["agent--ts-reviewer"]["keywords"] == ["a", "b"]


def test_keywords_limits_are_rejected(env):
    _stage(env)
    assert _apply(env, keywords=[f"k{i}" for i in range(17)])["reason"] == "keywords_too_many"
    assert _apply(env, keywords=["x" * 41])["reason"] == "keyword_too_long"
    assert agent_review.overrides("claude", env) == {}


def test_review_without_keywords_stays_valid(env):
    _stage(env)
    _apply(env)
    path = agent_review._store("claude", env)
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["agents"]["agent--ts-reviewer"]["keywords"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert "agent--ts-reviewer" in agent_review.overrides("claude", env)


def test_candidate_puts_keyword_lines_right_after_the_name(env):
    _stage(env)
    _apply(env, keywords="revisione codice, tipi statici")
    overrides = agent_review.overrides("claude", env)
    aliases = _candidate(sources_dir("claude", env), {"name": "agent--ts-reviewer"}, overrides)["aliases"]
    assert aliases[0] == "agent--ts-reviewer"
    assert "revisione codice" in aliases[1] and len(aliases) <= 32


def test_cli_keywords_end_to_end(env, monkeypatch, capsys):
    monkeypatch.setenv("FSR_HOME", env["FSR_HOME"])
    _stage(env)
    assert main(["review-agents", "apply", "agent--ts-reviewer", "--description", GOOD, "--label", "ts review",
                 "--description-vs-prompt", "2", "--name-vs-description", "4",
                 "--keywords", "Revisione, tipi"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "ok"
    assert agent_review.overrides("claude", env)["agent--ts-reviewer"]["keywords"] == ["revisione", "tipi"]


def test_installed_command_describes_the_three_review_phases(tmp_path):
    env = {"FSR_HOME": str(tmp_path / "fsr")}
    result = install("claude", home=tmp_path / "home", env=env, python="py")
    body = open(result["command"], encoding="utf-8").read()
    for action in ("list", "show", "apply"):
        assert f'"py" -m fastskillretrieval review-agents {action}' in body
    assert "--agent claude" in body and "40" in body and "300" in body and "--if-stale" in body
