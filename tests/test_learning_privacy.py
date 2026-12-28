"""Local learning data: off unless chosen, bounded in time, erasable, and never in the way."""

import json
import os
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from test_prompt_hook import HOOK, PROMPT, _context, _registry, _skill, pytestmark  # noqa: F401

from fastskillretrieval import cli
from fastskillretrieval.install_agent import install

SENTINELS = ("zqprompt", "zqtool", "zqanswer")
REVIEW = "fsr-learning-routine"


def _env(tmp_path: Path, mode: str | None, extra: dict) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("FSR_")}
    user = str(tmp_path / "user")
    env |= {"HOME": user, "USERPROFILE": user, "FSR_HOME": str(tmp_path / "fsr"), **extra}
    if mode is not None:
        env["FSR_LEARNING_MODE"] = mode
    return env


def _emit(tmp_path: Path, event: dict, mode: str | None = None, **extra):
    process = subprocess.run(
        ["node", str(HOOK), "claude"],
        input=json.dumps({"session_id": "s", **event}),
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=True,
        env=_env(tmp_path, mode, extra),
    )
    for secret in SENTINELS:
        assert secret not in process.stderr
    return json.loads(process.stdout) if process.stdout.strip() else None


def _catalogue(tmp_path: Path) -> Path:
    home = tmp_path / "fsr"
    _registry(home, {"k8s": "skill"})
    _skill(home, "k8s", "Check Kubernetes probes.")
    (tmp_path / "user").mkdir()
    return home


def _turn(tmp_path: Path, mode: str | None, **extra):
    """One whole turn with a different secret in the prompt, the tool traffic and the answer."""
    first = _emit(tmp_path, {"prompt": f"{PROMPT} zqprompt"}, mode, **extra)
    _emit(
        tmp_path,
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "Skill",
            "tool_input": {"skill": "k8s", "args": "zqtool"},
            "tool_response": {"output": "zqtool"},
        },
        mode,
        **extra,
    )
    stop = {"hook_event_name": "Stop", "last_assistant_message": "zqanswer"}
    _emit(tmp_path, stop, mode, **extra)
    _emit(tmp_path, {"hook_event_name": "SessionStart"}, mode, **extra)
    start = {"hook_event_name": "SubagentStart", "agent_type": REVIEW, "agent_id": "a"}
    _emit(tmp_path, start, mode, **extra)
    return first


def _containing(tmp_path: Path, secret: str) -> set[str]:
    """Every file under FSR_HOME and HOME (databases and their side files too) holding secret."""
    return {
        path.relative_to(tmp_path).as_posix()
        for path in tmp_path.rglob("*")
        if path.is_file() and secret.encode() in path.read_bytes()
    }


@pytest.mark.parametrize("mode", [None, "off", "", "nonsense"])
def test_nothing_is_collected_unless_chosen(tmp_path, mode):
    home = _catalogue(tmp_path)
    assert "Check Kubernetes probes." in _context(_turn(tmp_path, mode))
    for secret in SENTINELS:
        assert _containing(tmp_path, secret) == set()
    assert not (home / "learning").exists()


def test_errors_with_collection_off_leave_no_trace(tmp_path):
    home = _catalogue(tmp_path)
    (home / "index" / "claude" / "registry.sqlite3").write_bytes(b"not a database")
    assert _turn(tmp_path, None) is None
    for secret in SENTINELS:
        assert _containing(tmp_path, secret) == set()
    assert not (home / "learning").exists()


def test_suggest_mode_writes_only_the_search_terms_of_misses(tmp_path):
    _catalogue(tmp_path)
    before = {path for path in tmp_path.rglob("*") if path.is_file()}
    _emit(tmp_path, {"prompt": "zqprompt salve"}, None, FSR_MODE="suggest")
    _turn(tmp_path, None, FSR_MODE="suggest")
    written = {path for path in tmp_path.rglob("*") if path.is_file()} - before
    assert [path.name for path in written] == ["suggestions.jsonl"]
    assert _containing(tmp_path, "zqprompt") == {"fsr/suggestions.jsonl"}
    assert _containing(tmp_path, "zqtool") == _containing(tmp_path, "zqanswer") == set()


def test_an_explicit_choice_keeps_collecting(tmp_path):
    _catalogue(tmp_path)
    _turn(tmp_path, "collect")
    for secret in SENTINELS[::2]:
        assert _containing(tmp_path, secret) == {"fsr/learning/reviews.sqlite3"}


def test_learning_commands_say_that_collection_is_off(tmp_path):
    home = _catalogue(tmp_path)
    for command in ("/fsr-learn-auto", "/fsr-learn-manual"):
        event = {"hook_event_name": "UserPromptSubmit", "prompt": command}
        assert "FSR_LEARNING_MODE=collect" in _context(_emit(tmp_path, event))
    assert not (home / "learning").exists()


def test_banner_offers_learning_only_when_it_is_on(tmp_path):
    _catalogue(tmp_path)
    start = {"hook_event_name": "SessionStart"}
    assert "/fsr-learn-auto" not in _emit(tmp_path, start)["systemMessage"]
    assert "/fsr-learn-auto" in _emit(tmp_path, start, "collect")["systemMessage"]


# ---- retention -------------------------------------------------------------------------------


def _database(tmp_path: Path) -> Path:
    return tmp_path / "fsr" / "learning" / "reviews.sqlite3"


def _rows(tmp_path: Path, sql: str) -> list:
    with closing(sqlite3.connect(_database(tmp_path))) as db:
        return db.execute(sql).fetchall()


def _age(tmp_path: Path, days: int, legacy: bool = False) -> None:
    at = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    with closing(sqlite3.connect(_database(tmp_path))) as db, db:
        db.execute("UPDATE cases SET dossier=json_set(dossier, '$.at', ?)", (at,))
        db.execute(
            "UPDATE cases SET dossier=json_set(dossier, '$.previous.at', ?) "
            "WHERE json_extract(dossier, '$.previous') IS NOT NULL",
            (at,),
        )
        if legacy:
            db.execute("UPDATE cases SET dossier=json_remove(dossier, '$.retention')")


def _old_case(tmp_path: Path, days: int, legacy: bool = False) -> None:
    _catalogue(tmp_path)
    _turn(tmp_path, "collect")
    with closing(sqlite3.connect(_database(tmp_path))) as db, db:
        db.execute("INSERT INTO drafts SELECT id, 'token', 'zqverdict' FROM cases")
        db.execute("INSERT INTO automatic_reviews SELECT id, 'zqverdict' FROM cases")
        db.execute("INSERT INTO review_models SELECT id, 'zqverdict', 'zqverdict' FROM cases")
    _age(tmp_path, days, legacy)


@pytest.mark.parametrize("days,setting,kept", [
    (31, None, False),
    (29, None, True),
    (31, "0", True),
    (31, "45", True),
    (8, "7", False),
    (31, "soon", False),
])
def test_cases_expire_and_their_text_leaves_the_file(tmp_path, days, setting, kept):
    _old_case(tmp_path, days)
    extra = {} if setting is None else {"FSR_LEARNING_DAYS": setting}
    _emit(tmp_path, {"prompt": PROMPT, "session_id": "later"}, "collect", **extra)
    for secret in ("zqprompt", "zqanswer", "zqverdict"):
        assert bool(_containing(tmp_path, secret)) is kept, secret
    assert len(_rows(tmp_path, "SELECT 1 FROM cases")) == (2 if kept else 1)


def test_a_newer_case_drops_the_expired_text_it_quoted(tmp_path):
    _old_case(tmp_path, 31)
    # Same session: the new dossier quotes the previous turn.
    _emit(tmp_path, {"prompt": PROMPT}, "collect", FSR_LEARNING_DAYS="0")
    with closing(sqlite3.connect(_database(tmp_path))) as db, db:
        db.execute(
            "UPDATE cases SET dossier=json_set(dossier, '$.at', ?) "
            "WHERE json_extract(dossier, '$.previous') IS NOT NULL",
            (datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),),
        )
    _emit(tmp_path, {"prompt": PROMPT, "session_id": "later"}, "collect")
    assert _containing(tmp_path, "zqprompt") == _containing(tmp_path, "zqanswer") == set()


def test_expiry_also_drops_leftovers_of_earlier_writes(tmp_path):
    _old_case(tmp_path, 31)
    with closing(sqlite3.connect(_database(tmp_path))) as db:
        db.execute("PRAGMA secure_delete=OFF")
        with db:
            db.execute("CREATE TABLE scratch(body TEXT)")
            db.execute("INSERT INTO scratch VALUES(?)", ("zqleftover " * 2000,))
        with db:
            db.execute("DELETE FROM scratch")
    assert _containing(tmp_path, "zqleftover")
    _emit(tmp_path, {"prompt": PROMPT, "session_id": "later"}, "collect")
    assert _containing(tmp_path, "zqleftover") == set()


def test_cases_collected_before_retention_stay_until_the_user_sets_days(tmp_path):
    _old_case(tmp_path, 400, legacy=True)
    _emit(tmp_path, {"prompt": PROMPT, "session_id": "later"}, "collect")
    assert _containing(tmp_path, "zqprompt")
    _emit(tmp_path, {"prompt": PROMPT, "session_id": "later"}, "collect", FSR_LEARNING_DAYS="30")
    assert _containing(tmp_path, "zqprompt") == set()


def test_nothing_is_deleted_while_collection_is_off(tmp_path):
    _old_case(tmp_path, 400)
    _emit(tmp_path, {"prompt": PROMPT, "session_id": "later"}, None, FSR_LEARNING_DAYS="1")
    assert _containing(tmp_path, "zqprompt")


# ---- export and delete -----------------------------------------------------------------------


def _cli(tmp_path, monkeypatch, capsys, *args) -> tuple[int, dict]:
    monkeypatch.setenv("FSR_HOME", str(tmp_path / "fsr"))
    code = cli.main(["learning", *args])
    return code, json.loads(capsys.readouterr().out)


def test_export_holds_names_counts_and_judgments_only(tmp_path, monkeypatch, capsys):
    _catalogue(tmp_path)
    _turn(tmp_path, "collect")
    verdict = {
        "decision": "inject", "tool_intent": "needed", "intent": "zqverdict",
        "evidence": "zqverdict", "rationale": "zqverdict", "expected": ["k8s", "zqverdict text"],
        "items": [{"name": "k8s", "kind": "skill", "label": "relevant", "reason": "zqverdict"}],
    }
    with closing(sqlite3.connect(_database(tmp_path))) as db, db:
        update = "UPDATE cases SET verdict=?, source='user', state='done'"
        db.execute(update, (json.dumps(verdict),))
        db.execute(
            "UPDATE cases SET dossier=json_set(dossier, '$.calls[#]', json(?))",
            (json.dumps({"tool": "Skill", "target": "zqtool free text"}),),
        )
    code, report = _cli(tmp_path, monkeypatch, capsys, "export")
    text = json.dumps(report)
    assert code == 0 and not [s for s in (*SENTINELS, "zqverdict", PROMPT[:12]) if s in text]
    [case] = report["cases"]
    assert len(case.pop("id")) == 16
    assert case == {
        "source": "user", "decision": "inject", "tool_intent": "needed",
        "candidates": [{"name": "k8s", "kind": "skill", "label": "relevant"}],
        "shown": ["k8s"], "invoked": ["k8s"], "expected": ["k8s"],
    }
    assert report["totals"] == {"cases": 1, "judged": 1}


def test_delete_erases_collected_cases_and_search_terms(tmp_path, monkeypatch, capsys):
    home = _catalogue(tmp_path)
    _turn(tmp_path, "collect")
    _emit(tmp_path, {"prompt": "zqprompt salve"}, None, FSR_MODE="suggest")
    code, report = _cli(tmp_path, monkeypatch, capsys, "delete")
    assert code == 0 and report["status"] == "ok"
    for secret in SENTINELS:
        assert _containing(tmp_path, secret) == set()
    assert not (home / "learning").exists() and not (home / "suggestions.jsonl").exists()
    assert (home / "index" / "claude" / "registry.sqlite3").is_file()


def test_export_and_delete_create_nothing(tmp_path, monkeypatch, capsys):
    code, report = _cli(tmp_path, monkeypatch, capsys, "export")
    assert code == 0 and report["cases"] == []
    code, report = _cli(tmp_path, monkeypatch, capsys, "delete")
    assert code == 0 and report["deleted"] == []
    assert not (tmp_path / "fsr").exists()


def test_a_failed_delete_is_reported(tmp_path, monkeypatch, capsys):
    (tmp_path / "fsr").mkdir()
    (tmp_path / "fsr" / "learning").write_text("not a folder", encoding="utf-8")
    code, report = _cli(tmp_path, monkeypatch, capsys, "delete")
    assert code == 2 and report["status"] == "error"


# ---- retrieval goes on -----------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["collect", "auto", "manual"])
def test_retrieval_continues_when_the_database_is_busy(tmp_path, mode):
    _catalogue(tmp_path)
    _turn(tmp_path, "collect")
    with closing(sqlite3.connect(_database(tmp_path), isolation_level=None)) as db:
        db.execute("BEGIN EXCLUSIVE")
        out = _emit(tmp_path, {"prompt": PROMPT, "session_id": "other"}, mode)
    assert "Check Kubernetes probes." in _context(out)
    assert "learning storage unavailable" in out["systemMessage"]


@pytest.mark.parametrize("mode", ["collect", "auto"])
@pytest.mark.parametrize("blocked", ["learning", "learning/reviews.sqlite3"])
def test_retrieval_continues_when_the_storage_cannot_be_opened(tmp_path, mode, blocked):
    home = _catalogue(tmp_path)
    if blocked == "learning":
        (home / blocked).write_text("in the way", encoding="utf-8")
    else:
        (home / blocked).mkdir(parents=True)
    out = _emit(tmp_path, {"prompt": PROMPT}, mode)
    assert "Check Kubernetes probes." in _context(out)
    assert "learning storage unavailable" in out["systemMessage"]


def test_parallel_sessions_all_get_their_results(tmp_path):
    _catalogue(tmp_path)
    running = [
        subprocess.Popen(
            ["node", str(HOOK), "claude"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=_env(tmp_path, "collect", {}),
        )
        for _ in range(8)
    ]
    for number, process in enumerate(running):
        process.stdin.write(json.dumps({"prompt": PROMPT, "session_id": f"p{number}"}))
        process.stdin.close()
    for process in running:
        out = json.loads(process.stdout.read())
        assert process.wait(30) == 0 and "Check Kubernetes probes." in _context(out)
    assert len(_rows(tmp_path, "SELECT DISTINCT session FROM cases")) == 8


def test_installer_and_commands_say_learning_is_opt_in(tmp_path):
    result = install("claude", home=tmp_path / "home", env={"FSR_HOME": str(tmp_path / "fsr")})
    assert "FSR_LEARNING_MODE=collect" in result["learning"]
    command = tmp_path / "home" / ".claude" / "commands" / "fsr-learn-auto.md"
    assert "FSR_LEARNING_MODE=collect" in command.read_text(encoding="utf-8")
    codex = install("codex", home=tmp_path / "home", env={"FSR_HOME": str(tmp_path / "fsr")})
    assert "learning" not in codex
