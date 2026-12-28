"""Operator commands over the local learning data. Nothing here runs from a hook.

The data is what ``assets/fsr-learning.cjs`` stores in <FSR_HOME>/learning/reviews.sqlite3, plus
the search terms ``FSR_MODE=suggest`` appends to <FSR_HOME>/suggestions.jsonl.
Reports built here carry no free text: opaque ids, resource names, counts and judgments.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
from contextlib import closing

from .agent_index import fsr_home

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


def cases(env=None) -> list[dict]:
    """Every collected case reduced to names and judgments. Creates nothing."""
    database = fsr_home(env) / "learning" / "reviews.sqlite3"
    if not database.is_file():
        return []
    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT id,dossier,verdict,source FROM cases ORDER BY rowid").fetchall()
    return [_case(*row) for row in rows]


def _case(identity: str, dossier: str, verdict: str, source: str) -> dict:
    dossier, verdict = _json(dossier), _json(verdict)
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
        label = labels.get((name, kind))
        candidates.append({"name": name, "kind": kind, "label": label if label in LABELS else None})
        if item.get("id") in delivered:
            shown.append(name)
    names = {item["name"] for item in candidates}
    expected = verdict.get("expected")
    return {
        "id": hashlib.sha256(identity.encode()).hexdigest()[:16],
        "source": source if source in ("llm", "user") else None,
        "decision": verdict.get("decision") if verdict.get("decision") in DECISIONS else None,
        "tool_intent": verdict.get("tool_intent")
        if verdict.get("tool_intent") in INTENTS
        else None,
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
