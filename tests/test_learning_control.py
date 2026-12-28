"""Controlled learning: counters that admit ignorance, explicit and reversible card changes."""

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from fastskillretrieval import agent_review, cli, index_generations, learning_control
from fastskillretrieval.agent_index import init_index

FOLDER = "agent--ingress-reviewer"
ORIGINAL = "Reviews kubernetes ingress manifests for staging clusters and reports risky settings."
NEW = "Audits ingress manifests of a staging cluster: probes, TLS, routing and resource limits."


def _setup(tmp_path: Path, monkeypatch):
    user = tmp_path / "user"
    agent = user / ".claude" / "agents" / "ingress-reviewer.md"
    agent.parent.mkdir(parents=True)
    agent.write_text(f"---\nname: ingress-reviewer\ndescription: {ORIGINAL}\n---\nReview it.\n")
    monkeypatch.setenv("HOME", str(user))
    monkeypatch.setenv("USERPROFILE", str(user))
    monkeypatch.setenv("FSR_HOME", str(tmp_path / "fsr"))
    monkeypatch.chdir(tmp_path)
    init_index("claude", home=user, project=tmp_path)


def _cli(capsys, *args) -> tuple[int, dict]:
    code = cli.main(["learning", *args])
    return code, json.loads(capsys.readouterr().out)


def _cases(tmp_path: Path, *cases: tuple[dict, dict | None]) -> None:
    folder = tmp_path / "fsr" / "learning"
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "reviews.sqlite3")) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY, session TEXT, mode TEXT, "
            "state TEXT, dossier TEXT, reviewer TEXT, card TEXT, verdict TEXT, source TEXT)"
        )
        for number, (dossier, verdict) in enumerate(cases):
            db.execute(
                "INSERT INTO cases(id,dossier,verdict,source) VALUES(?,?,?,?)",
                (
                    f"c{number}",
                    json.dumps({"prompt": "zqprompt", "response": "zqanswer", **dossier}),
                    json.dumps(verdict) if verdict else None,
                    "user" if verdict else None,
                ),
            )


def _candidate(name: str, kind: str) -> dict:
    return {"name": name, "kind": kind, "id": f"{kind}-{name}", "description": "d"}


SKILL, AGENT, COMMAND = (
    _candidate("probe", "skill"),
    _candidate("ingress-reviewer", "agent"),
    _candidate("deploy", "command"),
)


def _by_name(report: dict) -> dict:
    return {item.pop("name"): item for item in report["resources"]}


def test_counters_keep_unknown_apart_from_zero(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FSR_HOME", str(tmp_path / "fsr"))
    first = {
        "candidates": [SKILL, AGENT, COMMAND],
        "shown_candidates": [SKILL["id"], COMMAND["id"]],
        "calls": [
            {"tool": "Skill", "target": "probe"},
            {"tool": "Skill", "target": "probe"},
            {"tool": "Agent", "target": "general-purpose"},
        ],
    }
    first["candidates"] += [_candidate("free prompt text", "skill"), {"name": "no-kind"}]
    verdict = {"items": [{"name": "probe", "kind": "skill", "label": "relevant"},
                         {"name": "deploy", "kind": "command", "label": "irrelevant"},
                         {"name": "ingress-reviewer", "kind": "skill", "label": "relevant"},
                         {"name": "ingress-reviewer", "kind": "agent", "label": "maybe"},
                         {"name": "absent", "kind": "agent", "label": "relevant"}]}
    _cases(tmp_path, (first, verdict), ({"candidates": [SKILL], "shown_candidates": []}, None))
    code, report = _cli(capsys, "counts")
    assert code == 0 and "zqprompt" not in json.dumps(report)
    found = _by_name(report)
    assert found["probe"] == {"kind": "skill", "proposed": 2, "shown": 1, "invoked": 2,
                              "applied": None, "judged_useful": 1}
    assert found["ingress-reviewer"] == {"kind": "agent", "proposed": 1, "shown": 0,
                                         "invoked": 0, "applied": None, "judged_useful": None}
    assert found["deploy"] == {"kind": "command", "proposed": 1, "shown": 1, "invoked": None,
                               "applied": None, "judged_useful": 0}
    assert found["general-purpose"] == {"kind": "agent", "proposed": 0, "shown": None,
                                        "invoked": 1, "applied": None, "judged_useful": None}


def test_shown_is_unknown_when_the_case_never_recorded_it(tmp_path, monkeypatch):
    env = {"FSR_HOME": str(tmp_path / "fsr")}
    _cases(tmp_path, ({"candidates": [SKILL]}, None))
    assert learning_control.counts(env)["resources"][0]["shown"] is None
    assert learning_control.counts({"FSR_HOME": str(tmp_path / "empty")})["resources"] == []
    assert not (tmp_path / "empty").exists()


# ---- proposals -------------------------------------------------------------------------------


def _indexed(tmp_path: Path) -> str:
    active = index_generations.data_home(tmp_path / "fsr", "claude")
    with closing(sqlite3.connect(active / "index" / "claude" / "registry.sqlite3")) as db:
        rows = db.execute(
            "SELECT f.description FROM capability_fts f JOIN capabilities c "
            "ON c.id=f.capability_id WHERE c.name=?",
            (FOLDER,),
        ).fetchall()
    assert len(rows) == 1, "the agent must stay indexed"
    return rows[0][0]


def _propose(capsys, description: str = NEW) -> tuple[int, dict]:
    return _cli(
        capsys, "propose", FOLDER, "--description", description, "--label", "ingress auditor",
        "--description-vs-prompt", "3", "--name-vs-description", "4",
    )


def _report(tmp_path: Path, later_from="2026-02-01", later_file="later.json", **changes) -> list:
    (tmp_path / "dev.json").write_text("[1]")
    (tmp_path / "later.json").write_text("[2]")
    (tmp_path / "final.json").write_text("[3]")
    report = {
        "development": {"cases_file": "dev.json", "from": "2026-01-01", "to": "2026-01-31"},
        "later": {"cases_file": later_file, "from": later_from, "to": "2026-02-28"},
        **changes,
    }
    (tmp_path / "report.json").write_text(json.dumps(report))
    return ["--report", str(tmp_path / "report.json"),
            "--final-test", str(tmp_path / "final.json")]


def test_a_proposal_changes_nothing_until_applied_and_can_be_undone(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)
    _cases(tmp_path, ({"candidates": [AGENT], "shown_candidates": []}, None))
    original = _indexed(tmp_path)

    code, proposal = _propose(capsys)
    assert code == 0 and proposal["proposal"] == 1 and proposal["state"] == "proposed"
    assert proposal["reason"] == {"proposed": 1, "shown": 0, "invoked": 0, "applied": None,
                                  "judged_useful": None}
    assert f'- "description": "{ORIGINAL}"' in proposal["diff"]
    assert f'+ "description": "{NEW}"' in proposal["diff"]
    stored = (tmp_path / "fsr" / "proposals" / "claude.json").read_text()
    assert "zqprompt" not in stored and "zqanswer" not in stored
    init_index("claude", home=tmp_path / "user", project=tmp_path, if_stale=True)
    assert _indexed(tmp_path) == original

    code, applied = _cli(capsys, "apply", "1", *_report(tmp_path))
    assert code == 0 and applied["state"] == "applied"
    assert "manifests of a staging cluster probes" in _indexed(tmp_path)

    code, undone = _cli(capsys, "rollback", "1")
    assert code == 0 and undone["state"] == "rolled_back"
    assert _indexed(tmp_path) == original
    assert agent_review.entry("claude", FOLDER) is None


def test_rollback_restores_the_previous_reviewed_card(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)
    previous = "A first reviewed description of this ingress agent, long enough to be accepted."
    agent_review.apply("claude", FOLDER, previous, "first review", 4, 4)
    _propose(capsys)
    assert _cli(capsys, "apply", "1", *_report(tmp_path))[0] == 0
    _propose(capsys, NEW + " Second version.")
    assert _cli(capsys, "apply", "2", *_report(tmp_path))[0] == 0
    assert _cli(capsys, "rollback", "1")[1]["reason"] == "card_changed"
    assert _cli(capsys, "rollback", "2")[0] == 0
    assert agent_review.entry("claude", FOLDER)["description"] == NEW
    assert _cli(capsys, "rollback", "1")[0] == 0
    assert agent_review.entry("claude", FOLDER)["description"] == previous
    assert "reviewed description of this ingress agent" in _indexed(tmp_path)


@pytest.mark.parametrize("arguments,reason", [
    ({"later_from": "2026-01-31"}, "windows_overlap"),
    ({"later_from": "2026-03-01"}, "invalid_report"),
    ({"later_file": "dev.json"}, "windows_share_cases"),
    ({"later_file": "final.json"}, "final_test_used"),
    ({"later_file": "copy.json"}, "final_test_used"),
    ({"later_file": "absent.json"}, "invalid_report"),
    ({"development": None}, "invalid_report"),
])
def test_an_unfit_offline_report_stops_the_apply(tmp_path, monkeypatch, capsys, arguments, reason):
    _setup(tmp_path, monkeypatch)
    _propose(capsys)
    (tmp_path / "copy.json").write_text("[3]")
    code, result = _cli(capsys, "apply", "1", *_report(tmp_path, **arguments))
    assert code == 2 and result == {"status": "rejected", "reason": reason}
    assert agent_review.entry("claude", FOLDER) is None


def test_apply_needs_the_report_and_the_declared_final_test(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)
    _propose(capsys)
    arguments = _report(tmp_path)
    assert _cli(capsys, "apply", "1")[1]["reason"] == "report_and_final_test_required"
    assert _cli(capsys, "apply", "1", *arguments[:2])[0] == 2
    for number in ("0", "7", "first"):
        assert _cli(capsys, "apply", number, *arguments)[1]["reason"] == "unknown_proposal"
    assert _cli(capsys, "rollback", "1")[1]["reason"] == "not_applied"
    assert _cli(capsys, "apply", "1", *arguments)[0] == 0
    assert _cli(capsys, "apply", "1", *arguments)[1]["reason"] == "not_proposed"


def test_a_stale_or_empty_proposal_is_refused(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)
    assert _cli(capsys, "propose", "agent--absent")[1]["status"] == "rejected"
    _propose(capsys)
    agent_review.apply("claude", FOLDER, NEW + " Reviewed meanwhile.", "other", 4, 4)
    assert _cli(capsys, "apply", "1", *_report(tmp_path))[1]["reason"] == "stale_proposal"
    agent_review.apply("claude", FOLDER, NEW, "ingress auditor", 3, 4)
    assert _propose(capsys)[1]["reason"] == "no_change"
    assert "Città" in _propose(capsys, NEW + " Città e perché.")[1]["diff"]


def test_the_rebuild_keeps_the_resources_of_the_given_project(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)
    project = tmp_path / "work"
    local = project / ".claude" / "agents" / "local-helper.md"
    local.parent.mkdir(parents=True)
    local.write_text(f"---\nname: local-helper\ndescription: {ORIGINAL}\n---\nHelp.\n")
    _propose(capsys)
    one_day = {"development": {"cases_file": "dev.json", "from": "2026-01-31", "to": "2026-01-31"}}
    arguments = _report(tmp_path, **one_day)
    for command in (["apply", "1", *arguments], ["rollback", "1"]):
        assert _cli(capsys, *command, "--project", str(project))[0] == 0
        active = index_generations.data_home(tmp_path / "fsr", "claude")
        assert (active / "sources" / "claude" / "agent--local-helper").is_dir()


def test_a_failed_rebuild_leaves_the_card_as_it_was(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)
    _propose(capsys)

    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(learning_control, "init_index", fail)
    code, result = _cli(capsys, "apply", "1", *_report(tmp_path))
    assert code == 2 and result == {"status": "error", "reason": "index_rebuild_failed: disk full"}
    assert agent_review.entry("claude", FOLDER) is None
    monkeypatch.undo()


def test_low_frequency_never_removes_a_resource(tmp_path, monkeypatch, capsys):
    _setup(tmp_path, monkeypatch)
    _cases(tmp_path, *[({"candidates": [AGENT], "shown_candidates": []}, None)] * 20)
    original = _indexed(tmp_path)
    assert _by_name(_cli(capsys, "counts")[1])["ingress-reviewer"]["invoked"] == 0
    shutil.rmtree(tmp_path / "fsr" / "learning")
    init_index("claude", home=tmp_path / "user", project=tmp_path)
    assert _indexed(tmp_path) == original
    assert not (tmp_path / "fsr" / "proposals").exists()
