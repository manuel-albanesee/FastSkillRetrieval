"""Regression probes for project-local index opt-in and side-effect-free candidate forecasts."""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
from pathlib import Path

import pytest

from fastskillretrieval.install_agent import install, uninstall
from test_prompt_hook import HOOK, PROMPT, _context, _registry, _skill, _run


GENERATION = "b" * 32


def _case(home: Path, prompt_id: str) -> dict:
    with sqlite3.connect(home / "learning" / "reviews.sqlite3") as db:
        row = db.execute("SELECT dossier FROM cases WHERE id LIKE ?", ("%/" + prompt_id,)).fetchone()
    assert row is not None
    return json.loads(row[0])


def _project(tmp_path):
    project = tmp_path / "project"
    cwd = project / "nested"
    cwd.mkdir(parents=True)
    (project / ".git").mkdir()
    root = project / ".fsr" / "experimental-index"
    active = root / "generations" / GENERATION
    _registry(active, {"k8s-distilled": "skill"})
    _skill(active, "k8s-distilled", "Project task instructions.")
    idx = active / "index" / "claude"
    (idx / "index.json").write_text(json.dumps({"generation": GENERATION, "signature": "b" * 64}))
    (idx / "distilled-cues.json").write_text("{}")
    (root / "current.json").write_text(json.dumps({"version": 1, "generation": GENERATION}))
    return cwd, root, active


def test_shadow_keeps_output_and_session_dedup_at_both_turns(tmp_path):
    entries = {"agent--k8s-analyst": "agent", "k8s-review": "skill", "k8s-test": "skill"}
    _registry(tmp_path, entries)
    for name in entries:
        _skill(tmp_path, name, "Original instructions for " + name)
    folder = tmp_path / "sessions"
    folder.mkdir()
    for sid in ("on", "off"):
        (folder / f"{sid}.json").write_text(json.dumps(["agent:k8s-analyst", "k8s-review"]))
    for i in range(2):
        results = []
        for sid in ("on", "off"):
            event = {"prompt": PROMPT, "session_id": sid, "prompt_id": f"{sid}-{i}"}
            results.append(_run(tmp_path, event, FSR_CANDIDATE_MODE="shadow" if sid == "on" else "off",
                                FSR_BODY_HITS="3", FSR_INTENT_MODE="off"))
        assert results[0] == results[1]
        assert (folder / "on.json").read_bytes() == (folder / "off.json").read_bytes()
        forecast = _case(tmp_path, f"on-{i}")
        control = _case(tmp_path, f"off-{i}")
        assert forecast["index_profile"] == "base"
        assert forecast["retrieval_route"] == "lexical"
        assert forecast["delivery"] == control["delivery"] == forecast["candidate_shadow"]["delivery"]
        assert "candidate_shadow" not in control
        assert forecast["candidate_shadow"]["items"][0] == {
            "id": "agent--k8s-analyst", "decision": "name", "reason": "agent_reference"
        }
        assert "Original instructions for k8s-review" not in _context(results[0])
        if i == 0:
            assert forecast["delivery"]["bodies"] == [{"name": "k8s-test", "status": "full"}]
        else:
            assert forecast["delivery"]["bodies"] == []


def test_shadow_name_decision_can_differ_from_actual_body(tmp_path):
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "Actual instructions.")
    event = {"prompt": "review kubernetes ingress audit approvals capacity scheduling permissions regional",
             "session_id": "name", "prompt_id": "name"}
    result = _run(tmp_path, event, FSR_CANDIDATE_MODE="shadow", FSR_INTENT_MODE="off")
    data = _case(tmp_path, "name")
    assert "Actual instructions." in _context(result)
    assert data["delivery"]["bodies"] == [{"name": "k8s-review", "status": "full"}]
    assert data["candidate_shadow"]["items"] == [
        {"id": "k8s-review", "decision": "name", "reason": "name_evidence"}]
    assert data["candidate_shadow"]["delivery"]["bodies"] == []


@pytest.mark.parametrize("prompt,ids", [
    ("hello stranger without reasonable matches", []),
    ("Repeat only this sentence: 'review the kubernetes ingress manifest for the staging cluster'.", ["k8s-review"]),
])
def test_shadow_records_zero_real_and_projected_delivery_for_no_output(tmp_path, prompt, ids):
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "Private local instructions.")
    event = {"prompt": prompt, "session_id": "zero", "prompt_id": "zero"}
    assert _run(tmp_path, event, FSR_CANDIDATE_MODE="shadow", FSR_INTENT_MODE="enforce") is None
    data = _case(tmp_path, "zero")
    expected = {"bodies": [], "contextBytes": 0, "capped": False}
    assert [row["id"] for row in data["candidates"]] == ids
    assert data["delivery"] == expected
    assert data["candidate_shadow"]["delivery"] == expected
    assert data["candidate_shadow"]["shown_candidates"] == []
    assert [item["decision"] for item in data["candidate_shadow"]["items"]] == ["discard"] * len(ids)
    assert not (tmp_path / "sessions").exists()


def test_shadow_preview_observes_utf8_caps(tmp_path):
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "è" * 3000)
    event = {"prompt": PROMPT, "session_id": "cap", "prompt_id": "cap"}
    response = _run(tmp_path, event, FSR_CANDIDATE_MODE="shadow", FSR_INJECT_LIMIT="1001")
    ctx = _context(response)
    data = _case(tmp_path, "cap")
    actual = data["delivery"]
    assert actual["capped"] and actual == data["candidate_shadow"]["delivery"]
    assert actual["bodies"] == [{"name": "k8s-review", "status": "partial"}]
    assert actual["contextBytes"] == len(ctx.encode("utf-8")) <= 1001
    assert "�" not in ctx


def test_installed_profile_is_opt_in_and_keeps_state_in_global_home(tmp_path):
    home = tmp_path / "global"
    _registry(home, {"k8s-base": "skill"})
    _skill(home, "k8s-base", "Global task instructions.")
    cwd, _, active = _project(tmp_path)
    user = tmp_path / "user"
    fsr_env = {"FSR_HOME": str(home)}
    install("claude", home=user, env=fsr_env, agent_listing=False)
    dirs = home / "hooks"
    assets = [dirs / "fsr-candidate-shadow.cjs", dirs / "fsr-index-profile.cjs"]
    assert all(asset.is_file() for asset in assets)

    def invoke(prompt_event, setting="0"):
        output = subprocess.run(
            ["node", str(dirs / HOOK.name), "claude"], input=json.dumps(prompt_event), text=True, capture_output=True,
            env={**os.environ, **fsr_env, "FSR_DISTILLED_INDEX": setting,
                 "FSR_CANDIDATE_MODE": "shadow", "FSR_LEARNING_MODE": "collect"},
            check=True,
        ).stdout
        return json.loads(output)

    event = {"prompt": PROMPT, "session_id": "installed", "cwd": str(cwd)}
    base = invoke({**event, "prompt_id": "base"})
    assert "Global task instructions." in _context(base)
    local = invoke({**event, "prompt_id": "distilled"}, "1")
    assert "Project task instructions." in _context(local)
    assert _case(home, "base")["index_profile"] == "base"
    assert _case(home, "distilled")["index_profile"] == "distilled"
    assert (home / "sessions" / "installed.json").is_file()
    assert not (active / "sessions").exists() and not (active / "learning").exists()
    assert "distilled index" in invoke({"hook_event_name": "SessionStart", "cwd": str(cwd)}, "1")["systemMessage"]
    uninstall("claude", home=user, env=fsr_env)
    assert not any(asset.exists() for asset in assets)


@pytest.mark.parametrize("invalid", ["traversal", "corrupt", "symlink"])
def test_invalid_profile_uses_base(tmp_path, invalid):
    home = tmp_path / "global"
    _registry(home, {"k8s-base": "skill"})
    _skill(home, "k8s-base", "Global task instructions.")
    cwd, root, active = _project(tmp_path)
    if invalid == "traversal":
        (root / "current.json").write_text(json.dumps({"version": 1, "generation": "../outside"}))
    elif invalid == "corrupt":
        (active / "index" / "claude" / "registry.sqlite3").write_text("not a database")
    else:
        pointer = root / "current.json"
        moved = tmp_path / "outside.json"
        pointer.rename(moved)
        try:
            pointer.symlink_to(moved)
        except OSError:
            pytest.skip("symlink creation unavailable")
    event = {"prompt": PROMPT, "session_id": "invalid", "prompt_id": "invalid", "cwd": str(cwd)}
    out = _run(home, event, FSR_DISTILLED_INDEX="1")
    assert "Global task instructions." in _context(out)
    assert _case(home, "invalid")["index_profile"] == "base"


def test_reviewer_does_not_see_shadow_and_posttooluse_preserves_it(tmp_path):
    _registry(tmp_path, {"k8s-review": "skill"})
    _skill(tmp_path, "k8s-review", "Actual instructions.")
    sid = "review"
    _run(tmp_path, {"prompt": PROMPT, "session_id": sid, "prompt_id": sid}, FSR_CANDIDATE_MODE="shadow")
    _run(tmp_path, {"hook_event_name": "PostToolUse", "session_id": sid, "tool_name": "Skill",
                    "tool_input": {"skill": "k8s-review"}}, FSR_CANDIDATE_MODE="shadow")
    db_path = tmp_path / "learning" / "reviews.sqlite3"
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE cases SET state='queued', mode='auto'")
    automated = _run(tmp_path, {"hook_event_name": "SubagentStart", "session_id": sid, "agent_id": "worker",
                                "agent_type": "fsr-learning-routine"})
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE cases SET state='waiting', mode='manual', card='review card'")

    manual_stop = _run(tmp_path, {"hook_event_name": "Stop", "session_id": sid})
    manual_reply = _run(tmp_path, {"hook_event_name": "UserPromptSubmit", "session_id": sid,
                                  "prompt": "I choose the first suggestion."})
    for surface in (_context(automated), manual_stop["systemMessage"], _context(manual_reply)):
        assert "candidate_shadow" not in surface and "intent_filter" not in surface
        assert "Actual instructions." in surface
    data = _case(tmp_path, sid)
    assert data["candidate_shadow"]["items"]
    assert data["calls"] == [{"tool": "Skill", "target": "k8s-review"}]


def test_distilled_learning_uses_selected_catalogue_and_global_queue(tmp_path):
    home = tmp_path / "global"
    _registry(home, {"k8s-base": "skill"})
    _skill(home, "k8s-base", "Global task instructions.")
    cwd, _, active = _project(tmp_path)
    for data in (home, active):
        with sqlite3.connect(data / "index" / "claude" / "registry.sqlite3") as db:
            db.execute("UPDATE capabilities SET status='disabled' WHERE name GLOB 'filler[0-9]*'")
    event = {"session_id": "learning", "cwd": str(cwd)}
    _run(home, {**event, "prompt": "/fsr-learn-auto"}, FSR_DISTILLED_INDEX="1")
    out = _run(home, {**event, "hook_event_name": "SubagentStart", "agent_id": "worker",
                      "agent_type": "fsr-learning-routine"}, FSR_DISTILLED_INDEX="1")
    context = _context(out)
    assert "k8s-distilled" in context and "Project task instructions." in context
    assert "k8s-base" not in context and not (active / "learning").exists()
    with sqlite3.connect(home / "learning" / "reviews.sqlite3") as db:
        data = db.execute("SELECT run FROM distillation_runs WHERE session='learning'").fetchone()
    assert [item["id"] for item in json.loads(data[0])["catalog"]] == ["k8s-distilled"]


def test_distilled_lookup_cannot_load_a_linked_definition(tmp_path):
    home = tmp_path / "global"
    _registry(home, {"k8s-base": "skill"})
    _skill(home, "k8s-base", "Global task instructions.")
    cwd, _, active = _project(tmp_path)
    file = active / "sources" / "claude" / "k8s-distilled" / "SKILL.md"
    outside = tmp_path / "outside.md"
    outside.write_text("External definition must not be read.")
    file.unlink()
    try:
        file.symlink_to(outside)
    except OSError:
        pytest.skip("symlink creation unavailable")
    event = {"prompt": PROMPT, "session_id": "unsafe", "prompt_id": "unsafe", "cwd": str(cwd)}
    out = _run(home, event, FSR_DISTILLED_INDEX="1", FSR_CANDIDATE_MODE="shadow")
    assert "External definition must not be read." not in _context(out)
    data = _case(home, "unsafe")
    assert data["delivery"]["bodies"] == data["candidate_shadow"]["delivery"]["bodies"] == []
