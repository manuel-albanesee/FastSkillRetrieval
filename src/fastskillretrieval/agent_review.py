"""Guided review of agent definitions, run by the agent in use right after ``init-index``.

No model or network here: the agent in use reads each definition (``show``), judges the description
against the prompt and the name against the description, and records the outcome with ``apply``. The code
only validates and persists. Reviews live in ``<FSR_HOME>/review/<agent>.json``, outside ``sources/`` (which
is replaced on every build); the original definitions are never touched.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from . import index_generations
from .agent_index import PREFIX, fsr_home
from .agent_quality import MIN_LENGTH, clean
from .capabilities import parse_definition

NAME_MAX = 40
DESCRIPTION_MAX = 300
PROMPT_MAX = 6000
KEYWORDS_MAX = 16
KEYWORD_MAX = 40
VERSION = 1
LIMITS = {"name_max": NAME_MAX, "description_max": DESCRIPTION_MAX, "description_min": MIN_LENGTH,
          "score_min": 1, "score_max": 5, "keywords_max": KEYWORDS_MAX, "keyword_max": KEYWORD_MAX}


def _store(agent: str, env=None) -> Path:
    return fsr_home(env) / "review" / f"{agent}.json"


def _load(agent: str, env=None) -> dict:
    try:
        value = json.loads(_store(agent, env).read_text(encoding="utf-8"))
        agents = value.get("agents") if isinstance(value, dict) else None
        return agents if isinstance(agents, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(agent: str, agents: dict, env=None) -> None:
    path = _store(agent, env)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps({"version": VERSION, "agents": agents}, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    os.replace(temporary, path)


def _fingerprint(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()[:16]


def _root(agent: str, env=None) -> Path:
    """Staged definitions of the active index. Resolve once per operation."""
    return index_generations.data_home(fsr_home(env), agent) / "sources" / agent


def _folders(root: Path) -> list[str]:
    if not root.is_dir():
        return []
    return sorted(
        d.name for d in root.iterdir()
        if d.is_dir() and d.name.startswith(PREFIX["agent"]) and (d / "SKILL.md").is_file()
    )


def _name(folder: str) -> str:
    return folder.removeprefix(PREFIX["agent"])


def _parsed(root: Path, folder: str) -> dict:
    return parse_definition(root / folder / "SKILL.md", "skill")


def _status(entry, fingerprint: str) -> str:
    if not isinstance(entry, dict):
        return "pending"
    return "reviewed" if entry.get("fingerprint") == fingerprint else "stale"


def list_agents(agent: str, env=None) -> list[dict]:
    reviews = _load(agent, env)
    rows = []
    root = _root(agent, env)
    for folder in _folders(root):
        file = root / folder / "SKILL.md"
        try:
            description = len(_parsed(root, folder)["description_original"].strip())
        except Exception:  # noqa: BLE001 - an unreadable definition is still listed
            description = 0
        name = _name(folder)
        rows.append({
            "folder": folder, "name": name, "status": _status(reviews.get(folder), _fingerprint(file)),
            "name_len": len(name), "description_len": description,
        })
    return rows


def show(agent: str, folder: str, env=None) -> dict:
    root = _root(agent, env)
    if folder not in _folders(root):
        return {"status": "rejected", "reason": "unknown_agent_folder"}
    parsed = _parsed(root, folder)
    return {
        "status": "ok", "folder": folder, "name": _name(folder),
        "description": parsed["description_original"].strip(),
        "prompt": parsed["definition"]["body"][:PROMPT_MAX],
        "limits": LIMITS,
    }


def _score(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 5


def _keywords(value):
    """Normalized list, or None when the value is not a list/comma string of strings."""
    if value is None:
        return []
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
        return None
    result, seen = [], set()
    for item in value:
        item = clean(item).lower()
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _input_problem(description, label, description_vs_prompt, name_vs_description) -> str | None:
    if not isinstance(description, str) or not isinstance(label, str):
        return "invalid_type"
    if not _score(description_vs_prompt) or not _score(name_vs_description):
        return "score_out_of_range"
    return None


def _text_problem(label: str, description: str) -> str | None:
    """Which limit the cleaned label or description breaks."""
    if not label or len(label) > NAME_MAX:
        return "label_too_long" if label else "label_empty"
    if len(description) < MIN_LENGTH:
        return "description_too_short"
    if len(description) > DESCRIPTION_MAX:
        return "description_too_long"
    return None


def _keywords_problem(words: list[str] | None) -> str | None:
    if words is None:
        return "invalid_type"
    if len(words) > KEYWORDS_MAX:
        return "keywords_too_many"
    if any(len(w) > KEYWORD_MAX for w in words):
        return "keyword_too_long"
    return None


def card(agent: str, folder: str, description: str, label: str, description_vs_prompt: int,
         name_vs_description: int, env=None, keywords=None) -> dict:
    """The entry ``apply`` would save ({"status": "ok", "entry"}), or why not. Writes nothing."""

    def rejected(reason: str) -> dict:
        return {"status": "rejected", "reason": reason}

    root = _root(agent, env)
    if not isinstance(folder, str) or folder not in _folders(root):
        return rejected("unknown_agent_folder")
    problem = _input_problem(description, label, description_vs_prompt, name_vs_description)
    if problem:
        return rejected(problem)
    label, description = clean(label), clean(description)
    words = _keywords(keywords)
    problem = _text_problem(label, description) or _keywords_problem(words)
    if problem:
        return rejected(problem)
    scores = {"description_vs_prompt": description_vs_prompt,
              "name_vs_description": name_vs_description}
    return {"status": "ok", "entry": {
        "fingerprint": _fingerprint(root / folder / "SKILL.md"),
        "description": description,
        "label": label,
        "keywords": words,
        "scores": scores,
    }}


def apply(agent: str, folder: str, description: str, label: str, description_vs_prompt: int,
          name_vs_description: int, env=None, keywords=None) -> dict:
    checked = card(agent, folder, description, label, description_vs_prompt, name_vs_description,
                   env, keywords)
    if checked["status"] != "ok":
        return checked
    restore(agent, folder, checked["entry"], env)
    return {"status": "ok", "reason": "saved", "folder": folder}


def entry(agent: str, folder: str, env=None) -> dict | None:
    return _load(agent, env).get(folder)


def restore(agent: str, folder: str, value: dict | None, env=None) -> None:
    """Set the saved review of one agent; None removes it."""
    agents = _load(agent, env)
    if value is None:
        agents.pop(folder, None)
    else:
        agents[folder] = value
    _save(agent, agents, env)


def _still_valid(entry, file: Path) -> bool:
    """Whether a saved review is well formed and was made on this very definition."""
    return (
        isinstance(entry, dict) and file.is_file()
        and entry.get("fingerprint") == _fingerprint(file)
        and isinstance(entry.get("description"), str) and isinstance(entry.get("label"), str)
        and bool(entry["label"]) and MIN_LENGTH <= len(entry["description"]) <= DESCRIPTION_MAX
    )


def overrides(agent: str, env=None, root: Path | None = None) -> dict[str, dict]:
    """Folder -> review still valid for the current definition; stale or bad entries are ignored.

    A build passes the ``root`` it has just staged, which is not published yet."""
    valid = {}
    root = root or _root(agent, env)
    for folder, entry in _load(agent, env).items():
        if not _still_valid(entry, root / folder / "SKILL.md"):
            continue
        words = entry.get("keywords")
        if not (isinstance(words, list) and all(isinstance(w, str) for w in words)):
            entry = {**entry, "keywords": []}
        valid[folder] = entry
    return valid


def digest(agent: str, env=None) -> str:
    try:
        return hashlib.sha256(_store(agent, env).read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


def summary(agent: str, env=None) -> dict:
    counts = {"pending": 0, "reviewed": 0, "stale": 0}
    for row in list_agents(agent, env):
        counts[row["status"]] += 1
    return {"status": "ok", "agent": agent, "total": sum(counts.values()), **counts}
