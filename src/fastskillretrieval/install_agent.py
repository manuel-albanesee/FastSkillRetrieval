"""Install FastSkillRetrieval into a coding agent: prompt hook + /fsr-init-index command.

Idempotent and non-destructive: existing settings are merged (never replaced), and every entry this
module adds is recognisable by the marker ``fsr-hook.cjs`` so ``uninstall`` removes only its own.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .agent_index import fsr_home
from . import learning_agents

MARKER = "fsr-hook.cjs"
ASSETS = Path(__file__).parent / "assets"
CLAUDE_HOOK_ASSETS = (
    "fsr-learning.cjs", "fsr-distillation.cjs", "fsr-intent.cjs", "fsr-intent-model.json",
    "fsr-index-profile.cjs", "fsr-candidate-shadow.cjs",
    "fsr-coding-taxonomy.cjs", "fsr-coding-vocabulary.json", "fsr-directory.cjs",
)
# Also used by the Codex hook (index generation and clause division): kept while either is.
SHARED_HOOK_ASSETS = ("fsr-index-profile.cjs", "fsr-clauses.cjs")
# Claude Code mod that shrinks the agent listing to the built-in agents (the prompt hook names the relevant
# others). Loaded through CLAUDE_CODE_PLUGIN_DIRS in the `env` block of ~/.claude/settings.json.
LISTING_MOD = "fsr-agent-listing"
PLUGIN_DIRS = "CLAUDE_CODE_PLUGIN_DIRS"
_MOD_LOCAL = shutil.ignore_patterns("listing.jsonl", "config.json", "*.test.ts", "types")


NODE_MINIMUM = "Node.js 22.16 or later in the 22 series, or 24 or later"
# Prints the version first, so it is known even when node:sqlite or FTS5 then fails.
NODE_PROBE = (
    "process.stdout.write(process.version);"
    "const {DatabaseSync} = require('node:sqlite');"
    "new DatabaseSync(':memory:').exec('CREATE VIRTUAL TABLE probe USING fts5(body)')"
)


def _node_warning() -> str | None:
    """Why the hook would stay silent with the `node` on PATH, or None when it can run."""
    needs = f"the prompt hook needs {NODE_MINIMUM}"
    node = shutil.which("node")
    if node is None:
        return f"Node.js not found on PATH: {needs}."
    try:
        probe = subprocess.run(
            [node, "-e", NODE_PROBE], capture_output=True, encoding="utf-8", errors="replace",
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"could not check Node.js ({type(error).__name__}): {needs}."
    if probe.returncode == 0:
        return None
    version = probe.stdout.strip() or "unknown version"
    return f"Node.js {version} has no node:sqlite with FTS5: {needs}."


def _plugin_dirs(config: dict, add: Path | None) -> None:
    """Drop every fsr-agent-listing entry from the env var, then append `add` (if given); other paths stay."""
    block = config.get("env")
    if block is None and add is None:
        return
    if block is not None and not isinstance(block, dict):
        raise ValueError("'env' must be an object")
    block = config.setdefault("env", {}) if block is None else block
    paths = [p for p in str(block.get(PLUGIN_DIRS, "")).split(os.pathsep) if p and Path(p).name != LISTING_MOD]
    if add is not None:
        paths.append(str(add))
    if paths:
        block[PLUGIN_DIRS] = os.pathsep.join(paths)
    else:
        block.pop(PLUGIN_DIRS, None)
        if not block:
            config.pop("env")

COMMAND_BODY = """---
description: Build or refresh the FastSkillRetrieval index of installed skills, subagents, commands
---

Run this command, wait for it to finish and report its JSON summary
(counts found, published, skipped):

```
"{python}" -m fastskillretrieval init-index --agent {agent} --project "$PWD" --if-stale
```

The index is rebuilt from scratch only when the installed skills/agents/commands changed since the last
build (status "current" means the existing index was reused). It is used by the prompt hook to suggest
relevant tools before a request reaches you. To force a rebuild, run the command without `--if-stale`. If the command fails, show the error and stop.

## Review agents (optional, resumable)

After the index is built you can review the subagent descriptions and names, one agent at a time.
Work only on agents whose status is "pending" or "stale"; stop whenever the user asks, because every
outcome is saved and the review resumes later.

1. List the agents and their status:

```
"{python}" -m fastskillretrieval review-agents list --agent {agent}
```

2. For each pending or stale agent, read its description and prompt (the folder looks like `agent--name`):

```
"{python}" -m fastskillretrieval review-agents show agent--name --agent {agent}
```

3. Judge the description against the prompt (what the agent really does) and the name against the
description, scoring each from 1 to 5. If a score is 3 or lower, rewrite the description and/or the name
label. Limits: name label at most 40 characters, description at most 300 characters (and at least 60);
shorter means fewer tokens and less noise in the listings. Record the outcome, even when nothing changed
(then pass the current description and name):

```
"{python}" -m fastskillretrieval review-agents apply agent--name --agent {agent} --description "..." --label "..." --keywords "..." --description-vs-prompt 4 --name-vs-description 5
```

`--keywords` takes up to 16 Italian words or short phrases (comma separated, each at most 40 characters)
that a user would type when asking for this job and that the English description does not contain; no
proper names of other tools.

A "rejected" status names the broken limit: fix the value and apply again. Originals are never modified.
When the review is finished, the next `init-index --if-stale` rebuilds the index by itself, because its
signature includes the review.
"""


def _targets(agent: str, home: Path) -> tuple[Path, Path]:
    """(hook config file, slash-command file) for the agent."""
    if agent == "claude":
        return (
            home / ".claude" / "settings.json",
            home / ".claude" / "commands" / "fsr-init-index.md",
        )
    if agent == "codex":
        return home / ".codex" / "hooks.json", home / ".codex" / "prompts" / "fsr-init-index.md"
    raise ValueError(f"unsupported agent: {agent}")


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} is not a JSON object")
    return value


def _entries(config: dict, event: str = "UserPromptSubmit") -> list:
    hooks = config.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("'hooks' must be an object")
    entries = hooks.setdefault(event, [])
    if not isinstance(entries, list):
        raise ValueError(f"'hooks.{event}' must be a list")
    return entries


def _ours(entry) -> bool:
    return isinstance(entry, dict) and any(
        MARKER in str(hook.get("command", ""))
        for hook in entry.get("hooks", [])
        if isinstance(hook, dict)
    )


def _save(path: Path, config: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not path.with_name(path.name + ".fsr-backup").exists():
        shutil.copy2(path, path.with_name(path.name + ".fsr-backup"))
    path.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _copy_assets(folder: Path, names) -> None:
    for name in names:
        shutil.copy2(ASSETS / name, folder / name)


def _hook_entry(hook: Path, agent: str) -> dict:
    return {"hooks": [{"type": "command", "command": f'node "{hook}" {agent}', "timeout": 5}]}


def _register_prompt_and_session(config: dict, hook: Path, agent: str) -> None:
    entries = [entry for entry in _entries(config) if not _ours(entry)]
    entries.append(_hook_entry(hook, agent))
    config["hooks"]["UserPromptSubmit"] = entries
    # The session banner (user-facing, costs the model no tokens) is registered for Claude Code only.
    starts = [entry for entry in _entries(config, "SessionStart") if not _ours(entry)]
    if agent == "claude":
        starts.append(_hook_entry(hook, agent))
    if starts:
        config["hooks"]["SessionStart"] = starts
    else:
        config["hooks"].pop("SessionStart", None)


def _install_claude_extras(config, hook: Path, home: Path, env, agent_listing: bool) -> str | None:
    """Learning hooks and the listing mod; returns the installed mod folder, if any."""
    learning_agents.commands(home)
    learning_agents.profiles(home, env)
    _copy_assets(hook.parent, CLAUDE_HOOK_ASSETS)
    for event, matcher in learning_agents.EVENTS.items():
        kept = [entry for entry in _entries(config, event) if not _ours(entry)]
        entry = _hook_entry(hook, "claude")
        if matcher:
            entry["matcher"] = matcher
        config["hooks"][event] = [*kept, entry]
    mod_dir = fsr_home(env) / "mods" / LISTING_MOD
    mod = None
    if agent_listing:
        # The user's config.json (mode, keep) in the installed copy survives a reinstall.
        shutil.copytree(ASSETS / LISTING_MOD, mod_dir, dirs_exist_ok=True, ignore=_MOD_LOCAL)
        mod = str(mod_dir)
    _plugin_dirs(config, mod_dir if agent_listing else None)
    return mod


def install(agent: str, home: Path | None = None, env=None, python: str | None = None,
            agent_listing: bool = True) -> dict:
    home = home or Path.home()
    config_file, command_file = _targets(agent, home)
    hook = fsr_home(env) / "hooks" / MARKER
    hook.parent.mkdir(parents=True, exist_ok=True)
    _copy_assets(hook.parent, (MARKER, *SHARED_HOOK_ASSETS))

    config = _load(config_file)
    _register_prompt_and_session(config, hook, agent)
    mod = None
    if agent == "claude":
        mod = _install_claude_extras(config, hook, home, env, agent_listing)
    _save(config_file, config)

    command_file.parent.mkdir(parents=True, exist_ok=True)
    command_file.write_text(
        COMMAND_BODY.format(python=python or sys.executable, agent=agent), encoding="utf-8"
    )
    # One-time notice for the user: the hook shows it in the agent's chat, then deletes this file.
    (fsr_home(env) / f"installed-{agent}").write_text("run /fsr-init-index\n", encoding="utf-8")
    result = {
        "status": "ok",
        "agent": agent,
        "hook": str(hook),
        "config": str(config_file),
        "command": str(command_file),
        "agent_listing_mod": mod,
        "next": "Run /fsr-init-index in the agent (or `fastskillretrieval init-index --agent "
        f"{agent}`) to build the search index.",
    }
    if agent == "claude":
        result["learning"] = (
            "off unless you start Claude Code with FSR_LEARNING_MODE=collect; cases then stay in "
            f"{fsr_home(env) / 'learning'} for FSR_LEARNING_DAYS (default 30)"
        )
    warning = _node_warning()
    if warning:
        result["warning"] = warning
    return result


def _remove_hooks(config_file: Path, agent: str) -> bool:
    """Drop our entries from an existing settings file; True when there were any."""
    if not config_file.exists():
        return False
    config = _load(config_file)
    removed = False
    events = learning_agents.EVENTS if agent == "claude" else ()
    for event in ("UserPromptSubmit", "SessionStart", *events):
        entries = _entries(config, event)
        kept = [entry for entry in entries if not _ours(entry)]
        removed = removed or len(kept) != len(entries)
        if kept:
            config["hooks"][event] = kept
        else:
            config["hooks"].pop(event, None)
    if not config["hooks"]:
        config.pop("hooks")
    if agent == "claude":
        _plugin_dirs(config, None)
    _save(config_file, config)
    return removed


def _unlink_hooks(env, names) -> None:
    for name in names:
        (fsr_home(env) / "hooks" / name).unlink(missing_ok=True)


def uninstall(agent: str, home: Path | None = None, env=None) -> dict:
    home = home or Path.home()
    config_file, command_file = _targets(agent, home)
    removed = _remove_hooks(config_file, agent)
    if command_file.exists():
        command_file.unlink()
    if agent == "claude":
        learning_agents.commands(home, remove=True)
        learning_agents.profiles(home, remove=True)
        _unlink_hooks(env, set(CLAUDE_HOOK_ASSETS) - set(SHARED_HOOK_ASSETS))
    other_settings, _ = _targets("claude" if agent == "codex" else "codex", home)
    if not any(_ours(entry) for entry in _entries(_load(other_settings))):
        _unlink_hooks(env, (MARKER, *SHARED_HOOK_ASSETS))
    (fsr_home(env) / f"installed-{agent}").unlink(missing_ok=True)
    if agent == "claude":  # the listing mod belongs to Claude Code only
        shutil.rmtree(fsr_home(env) / "mods" / LISTING_MOD, ignore_errors=True)
    return {"status": "ok", "agent": agent, "hook_removed": removed}
