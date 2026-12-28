"""Operator commands over the local learning data, and controlled learning. No hook runs them.

The data is what ``assets/fsr-learning.cjs`` stores in <FSR_HOME>/learning/reviews.sqlite3, plus
the search terms ``FSR_MODE=suggest`` appends to <FSR_HOME>/suggestions.jsonl.
Reports built here carry no free text: opaque ids, resource names, counts and judgments.

Controlled learning changes one reviewed agent card at a time: ``propose`` records a numbered
version (reason from the counters, diff) in <FSR_HOME>/proposals/claude.json, ``apply`` needs an
offline report over two disjoint windows, ``rollback`` restores the earlier card. Both rebuild the
index. Nothing here disables or removes a resource.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from . import agent_review
from .agent_index import fsr_home, init_index

NAME = re.compile(r"[\w.:-]{1,128}")
LABELS = ("relevant", "irrelevant", "uncertain")
DECISIONS = ("inject", "abstain", "uncertain")
INTENTS = ("needed", "unneeded", "uncertain")


def _json(text) -> dict:
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _named(value) -> bool:
    return isinstance(value, str) and NAME.fullmatch(value) is not None


def _dicts(value) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _stored(env=None) -> list[tuple]:
    """(id, dossier, verdict, source) of every collected case. Creates nothing."""
    database = fsr_home(env) / "learning" / "reviews.sqlite3"
    if not database.is_file():
        return []
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as db:
        return db.execute("SELECT id,dossier,verdict,source FROM cases ORDER BY rowid").fetchall()


def cases(env=None) -> list[dict]:
    """Every collected case reduced to names and judgments."""
    return [_case(*row) for row in _stored(env)]


def _one_of(value, allowed):
    return value if value in allowed else None


def _candidates(dossier: dict, verdict: dict) -> tuple[list[dict], list[str]]:
    """The proposed resources with their label, and the names of those that were shown."""
    labels = {
        (item.get("name"), item.get("kind")): item.get("label")
        for item in _dicts(verdict.get("items"))
    }
    candidates, shown = [], []
    delivered = dossier.get("shown_candidates") or []
    for item in _dicts(dossier.get("candidates")):
        name, kind = item.get("name"), item.get("kind")
        if not _named(name):
            continue
        label = _one_of(labels.get((name, kind)), LABELS)
        candidates.append({"name": name, "kind": kind, "label": label})
        if item.get("id") in delivered:
            shown.append(name)
    return candidates, shown


def _case(identity: str, dossier: str, verdict: str, source: str) -> dict:
    dossier, verdict = _json(dossier), _json(verdict)
    candidates, shown = _candidates(dossier, verdict)
    names = {item["name"] for item in candidates}
    expected = verdict.get("expected")
    return {
        "id": hashlib.sha256(identity.encode()).hexdigest()[:16],
        "source": _one_of(source, ("llm", "user")),
        "decision": _one_of(verdict.get("decision"), DECISIONS),
        "tool_intent": _one_of(verdict.get("tool_intent"), INTENTS),
        "candidates": candidates,
        "shown": shown,
        "invoked": [
            call["target"] for call in _dicts(dossier.get("calls")) if _named(call.get("target"))
        ],
        "expected": [name for name in expected if name in names]
        if isinstance(expected, list)
        else [],
    }


def export(env=None) -> dict:
    try:
        found = cases(env)
    except (OSError, sqlite3.Error) as error:
        return {"status": "error", "reason": type(error).__name__}
    judged = sum(1 for case in found if case["source"])
    return {"status": "ok", "cases": found, "totals": {"cases": len(found), "judged": judged}}


def delete(env=None) -> dict:
    """Erase the collected cases and the search terms. Index, cards and settings stay."""
    home = fsr_home(env)
    deleted = []
    try:
        for target in (home / "learning", home / "suggestions.jsonl"):
            if target.name == "learning" and target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            elif target.name != "learning" and target.is_file():
                target.unlink()
            elif target.exists():
                reason = f"unexpected_{target.name}"
                return {"status": "error", "reason": reason, "deleted": deleted}
            else:
                continue
            deleted.append(str(target))
    except OSError as error:
        return {"status": "error", "reason": type(error).__name__, "deleted": deleted}
    return {"status": "ok", "deleted": deleted}


# ---- counters --------------------------------------------------------------------------------

# Hosts report invocations of these through tools; a slash command typed by the user is unseen.
INVOCABLE = ("skill", "agent")


def _resource(found: dict, name: str, kind: str) -> dict:
    return found.setdefault(
        (name, kind),
        {"name": name, "kind": kind, "proposed": 0, "shown": None,
         "invoked": 0 if kind in INVOCABLE else None,
         "applied": None,  # no host says whether the instructions were followed
         "judged_useful": None},
    )


def _count_candidates(found: dict, dossier: dict) -> dict[str, dict]:
    """Count what one case proposed and showed; return its records by name."""
    delivered = dossier.get("shown_candidates")
    candidates = {}
    for item in _dicts(dossier.get("candidates")):
        if not _named(item.get("name")) or not _named(item.get("kind")):
            continue
        candidates[item["name"]] = record = _resource(found, item["name"], item["kind"])
        record["proposed"] += 1
        if isinstance(delivered, list):
            record["shown"] = (record["shown"] or 0) + (item.get("id") in delivered)
    return candidates


def _count_judgments(candidates: dict, verdict: dict) -> None:
    for item in _dicts(verdict.get("items")):
        record = candidates.get(item.get("name"))
        if record and item.get("kind") == record["kind"] and item.get("label") in LABELS:
            useful = item["label"] == "relevant"
            record["judged_useful"] = (record["judged_useful"] or 0) + useful


def _count_calls(found: dict, candidates: dict, dossier: dict) -> None:
    for call in _dicts(dossier.get("calls")):
        if not _named(call.get("target")):
            continue
        record = candidates.get(call["target"]) or _resource(
            found, call["target"], "skill" if call.get("tool") == "Skill" else "agent"
        )
        if record["invoked"] is not None:
            record["invoked"] += 1


def counts(env=None) -> dict:
    """Per resource: proposed, shown, invoked, applied, judged_useful. None means unknown."""
    try:
        rows = _stored(env)
    except (OSError, sqlite3.Error) as error:
        return {"status": "error", "reason": type(error).__name__}
    found: dict[tuple, dict] = {}
    for _, dossier, verdict, _ in rows:
        dossier, verdict = _json(dossier), _json(verdict)
        candidates = _count_candidates(found, dossier)
        _count_judgments(candidates, verdict)
        _count_calls(found, candidates, dossier)
    return {"status": "ok", "resources": [found[key] for key in sorted(found)]}


# ---- proposals -------------------------------------------------------------------------------

AGENT = "claude"  # learning is collected from Claude Code only
CARD = ("description", "label", "keywords")


def _rejected(reason: str) -> dict:
    return {"status": "rejected", "reason": reason}


def _store(env=None) -> Path:
    return fsr_home(env) / "proposals" / f"{AGENT}.json"


def _proposals(env=None) -> list[dict]:
    try:
        return json.loads(_store(env).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []  # any other problem is raised: never overwrite an unreadable history


def _save(proposals: list[dict], env=None) -> None:
    path = _store(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(proposals, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def propose(folder: str, description: str, label: str, description_vs_prompt: int,
            name_vs_description: int, keywords=None, env=None) -> dict:
    """Record a new version of an agent card with its reason and diff. The card is not touched."""
    checked = agent_review.card(AGENT, folder, description, label, description_vs_prompt,
                                name_vs_description, env, keywords)
    if checked["status"] != "ok":
        return checked
    before, after = agent_review.entry(AGENT, folder, env), checked["entry"]
    original = agent_review.show(AGENT, folder, env)
    old = before or {"description": original["description"], "label": original["name"],
                     "keywords": []}
    lines = [
        json.dumps({key: card.get(key) for key in CARD}, ensure_ascii=False, indent=1).splitlines()
        for card in (old, after)
    ]
    diff = "\n".join(difflib.unified_diff(*lines, "current", "proposed", lineterm=""))
    if not diff:
        return _rejected("no_change")
    totals = counts(env)
    if totals["status"] != "ok":
        return totals
    reason = next(
        (
            {key: value for key, value in item.items() if key not in ("name", "kind")}
            for item in totals["resources"]
            if (item["name"], item["kind"]) == (original["name"], "agent")
        ),
        None,  # never seen in a collected case
    )
    proposals = _proposals(env)
    proposal = {"proposal": len(proposals) + 1, "folder": folder, "state": "proposed",
                "reason": reason, "diff": diff, "before": before, "after": after}
    _save([*proposals, proposal], env)
    return {"status": "ok", **proposal}


def _window(value, folder: Path) -> tuple[date, date, Path, str]:
    start, end = date.fromisoformat(value["from"]), date.fromisoformat(value["to"])
    if start > end:
        raise ValueError("window ends before it starts")
    cases_file = (folder / value["cases_file"]).resolve()
    return start, end, cases_file, hashlib.sha256(cases_file.read_bytes()).hexdigest()


def check_report(report: Path, final_test: Path) -> str | None:
    """Why the offline report cannot support a change, or None.

    Only the separation of the data is checked, not the measured effect: the development window ends
    before the later one begins, and neither uses the cases declared as the final test."""
    try:
        value = json.loads(report.read_text(encoding="utf-8"))
        development, later = (
            _window(value[name], report.parent) for name in ("development", "later")
        )
        final = final_test.resolve()
        final_digest = hashlib.sha256(final.read_bytes()).hexdigest()
    except (OSError, ValueError, TypeError, KeyError):
        return "invalid_report"
    for _, _, cases_file, digest in (development, later):
        if cases_file == final or digest == final_digest:
            return "final_test_used"
    if later[0] <= development[1]:
        return "windows_overlap"
    if later[3] == development[3]:
        return "windows_share_cases"
    return None


def _switch(number: int, proposals: list[dict], old: str, new: str, state: str, project, env):
    """Replace card ``old`` with card ``new`` and rebuild the index; undo the card on failure."""
    proposal = proposals[number - 1]
    agent_review.restore(AGENT, proposal["folder"], proposal[new], env)
    try:
        init_index(AGENT, project=project or Path.cwd(), env=env, if_stale=True)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        agent_review.restore(AGENT, proposal["folder"], proposal[old], env)
        return {"status": "error", "reason": f"index_rebuild_failed: {error}"}
    proposal["state"] = state
    _save(proposals, env)
    return {"status": "ok", **proposal}


def _find(number: int | None, env=None) -> tuple[list[dict], dict | None]:
    proposals = _proposals(env)
    found = number is not None and 0 < number <= len(proposals)
    return proposals, proposals[number - 1] if found else None


def apply(number: int, report: Path | None, final_test: Path | None, project=None, env=None):
    if report is None or final_test is None:
        return _rejected("report_and_final_test_required")
    proposals, proposal = _find(number, env)
    if proposal is None:
        return _rejected("unknown_proposal")
    if proposal["state"] != "proposed":
        return _rejected("not_proposed")
    problem = check_report(report, final_test)
    if problem:
        return _rejected(problem)
    after = proposal["after"]
    checked = agent_review.card(AGENT, proposal["folder"], after["description"], after["label"],
                                after["scores"]["description_vs_prompt"],
                                after["scores"]["name_vs_description"], env, after["keywords"])
    current = agent_review.entry(AGENT, proposal["folder"], env)
    if checked.get("entry") != after or current != proposal["before"]:
        return _rejected("stale_proposal")  # the card or the definition changed since
    return _switch(number, proposals, "before", "after", "applied", project, env)


def rollback(number: int, project=None, env=None) -> dict:
    proposals, proposal = _find(number, env)
    if proposal is None:
        return _rejected("unknown_proposal")
    if proposal["state"] != "applied":
        return _rejected("not_applied")
    if agent_review.entry(AGENT, proposal["folder"], env) != proposal["after"]:
        return _rejected("card_changed")
    return _switch(number, proposals, "after", "before", "rolled_back", project, env)
